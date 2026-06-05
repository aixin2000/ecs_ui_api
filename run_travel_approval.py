#!/usr/bin/env python3
"""
差旅申请 → 逐节点审批 完整链路（独立脚本）

用法：
    .venv/bin/python run_travel_approval.py

流程：
    1. 申请人登录 → 暂存草稿 → 提交差旅申请 → 拿到 billNo
    2. DB 查 procInsId
    3. 审批循环（每轮）：
       a. 用申请人 session 调 getFlowIdentityLinks 获取当前节点审批人
       b. 若为空 → 全部审批完成，退出
       c. 逐个审批人：DB 查工号 → 登录 → 审批同意
       d. 等待工作流引擎推进到下一节点
"""

import hashlib
import json
import os
import sys
import random
import time
from datetime import date, datetime, timedelta

import requests as raw_requests

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from config.config import Config
from api.auth import ECSAuth
from api.ecs_client import ECSCostClient
from utils.db_helper import DBHelper


# ══════════════════════════════════════════════════════════════
# 配置（按需修改）
# ══════════════════════════════════════════════════════════════

APPLY_USER_NO = "229876"
APPLY_USER_PWD = "229876"
APPLY_USER_NAME = "艾鑫"
APPLY_USER_ID = 10010000000187
REASON = "差旅申请+审批自动测试"

MAX_APPROVAL_ROUNDS = 20        # 安全上限，防止死循环
RETRY_INTERVAL_SEC = 2          # 每轮之间等待工作流引擎的秒数
RETRY_MAX_ATTEMPTS = 8          # 单轮查询审批人的最大重试次数

# ── 审批人密码（优先查此表，找不到则重置密码后用工号登录）──
APPROVER_PASSWORDS = {
    "李威友": "215107",
    # "张三": "zhang_pass",   # 格式: "姓名": "密码"
}
PASSWORD_FALLBACKS = ["123456", "a123456"]


# ══════════════════════════════════════════════════════════════
# 输出工具
# ══════════════════════════════════════════════════════════════

def print_bar(char="=", width=60):
    print(char * width)


def print_step(round_num: int, title: str):
    print(f"\n{'─' * 55}")
    print(f"  【第 {round_num} 轮】{title}")
    print(f"{'─' * 55}")


def print_ok(msg: str = ""):
    text = f"  ✅  {msg}" if msg else "  ✅ OK"
    print(text)


def print_info(label: str, value):
    print(f"  📋 {label}: {value}")


def print_warn(msg: str):
    print(f"  ⚠️  {msg}")


def print_fail(msg: str):
    print(f"  ❌ {msg}")


# ══════════════════════════════════════════════════════════════
# 审批循环核心
# ══════════════════════════════════════════════════════════════

class TravelApprovalRunner:
    """差旅申请 + 逐节点审批 流程执行器"""

    def __init__(self, api_base=None, sgw_salt=None, admin_base_url=None, admin_token=None):
        self.api_base = api_base or Config.get().api_base
        self.sgw_salt = sgw_salt or Config.SGW_SALT

        # admin 配置
        self.admin_base_url = admin_base_url or "https://uat-admin-drp.mg-pen.com"
        self.admin_token = admin_token  # 不硬编码，留 None 让后续操作报明确错误

        # ── 申请人客户端（用于查询审批人）──
        self.auth = ECSAuth(
            base_url=self.api_base,
            sgw_salt=self.sgw_salt,
        )
        self.client = ECSCostClient(
            base_url=self.api_base,
            sgw_salt=self.sgw_salt,
        )

        self.db = DBHelper()

        # 运行时状态
        self.bill_no: str | None = None
        self.proc_ins_id: str | None = None
        self.approval_log: list[dict] = []  # 记录每轮审批详情

        # 动态登录 admin 获取 token（替代硬编码，防过期）
        fresh_token = self._admin_refresh_token("s0000", "@Smg123456")
        if fresh_token:
            self.admin_token = fresh_token

    # ── Admin 登录 ────────────────────────────────────────

    def _admin_refresh_token(self, employee_no: str = "s0000", password: str = "@Smg123456") -> str | None:
        """登录管理后台，获取 x-token。优先于硬编码 token，解决 token 过期问题。"""
        endpoint = "/mg/drp-user-api/userAccount/login"
        url = f"{self.admin_base_url}{endpoint}"
        body = {
            "employeeNo": employee_no,
            "password": password,
            "belongType": "DRP_ADMIN_LOGIN_USERS",
        }

        ts = int(time.time() * 1000)
        body_str = json.dumps(body, separators=(",", ":"), ensure_ascii=False)
        step1 = hashlib.md5(f"{endpoint}{body_str}{self.sgw_salt}".encode()).hexdigest()
        sign = hashlib.md5(f"{step1}{ts}".encode()).hexdigest()

        headers = {
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json",
            "X-SIGN": sign,
            "X-TIMESTAMP": str(ts),
            "X-TOKEN": "",
        }
        try:
            resp = raw_requests.post(
                url, data=body_str.encode("utf-8"), headers=headers, timeout=15,
            )
            data = resp.json()
            if data.get("code") in (200, 600):
                token = resp.cookies.get("x-token") or data.get("data", {}).get("token", "")
                print(f"  🔑 Admin 登录成功: {employee_no} (x-rid: {resp.headers.get('x-rid', 'N/A')})")
                return token
            print(f"  ⚠️ Admin 登录失败: {json.dumps(data, ensure_ascii=False)}")
            return None
        except Exception as e:
            print(f"  ⚠️ Admin 登录异常: {type(e).__name__}: {e}")
            return None

    # ── 日期工具 ────────────────────────────────────────

    @staticmethod
    def _random_travel_dates() -> dict:
        """
        在 2024-01-01 到 当天 之间随机选一天作为出差日期（同天往返）。
        返回 {"start_ms", "end_ms"} 毫秒时间戳。
        """
        start = date(2024, 1, 1)
        today = date.today()
        max_offset = (today - start).days
        pick = start + timedelta(days=random.randint(0, max_offset))

        start_dt = datetime.combine(pick, datetime.min.time())
        end_dt = datetime.combine(pick, datetime.max.time())

        return {
            "start_ms": int(start_dt.timestamp() * 1000),
            "end_ms": int(end_dt.timestamp() * 1000),
        }

    # ── Step 1: 提交差旅申请 ─────────────────────────────

    def submit_apply(self) -> bool:
        """登录 → 暂存 → 提交差旅申请"""
        print_bar()
        print("  Step 1: 提交差旅申请")
        print_bar()

        login_resp = self.auth.login(APPLY_USER_NO, APPLY_USER_PWD)
        code = login_resp.get("code")
        if code not in (200, 600):
            print_fail(f"登录失败: {login_resp}")
            return False
        print_ok(f"申请人 {APPLY_USER_NAME}({APPLY_USER_NO}) 登录成功")

        self.client.session = self.auth.session

        dates = self._random_travel_dates()
        info_date = datetime.fromtimestamp(dates["start_ms"] / 1000).strftime("%Y-%m-%d")
        print_info("出差日期", info_date)

        apply_user = {
            "id": APPLY_USER_ID,
            "no": APPLY_USER_NO,
            "name": APPLY_USER_NAME,
            "finalLevelDeptCode": "00321",
            "finalLevelDeptName": "测试组",
            "deptLinkCode": "00019:00138:00321",
            "deptLinkName": "数字化中心:研发部:测试组",
        }
        pay_company = {"companyCode": "1", "companyName": "上海晨光文具股份有限公司"}
        traffic = [{
            "standard": None, "amount": {"amount": 0},
            "ifCtrip": True, "leaveCityId": 4,
            "arriveCityName": "延安", "wayType": "ONE_WAY",
            "leaveCityName": "重庆", "areaType": "CITY",
            "kilometers": 0, "leaveAreaType": "CITY",
            "days": 1, "standardType": "FJ",
            "arriveCityId": 110,
            "beginAndEndTime": [None, None],
            "tableId": "row_test1",
        }]

        # 暂存
        draft = self.client.save_draft_travel_apply(
            apply_user=apply_user, pay_company=pay_company,
            reason=REASON,
            travel_user_no=APPLY_USER_NO, travel_user_name=APPLY_USER_NAME,
            traffic=traffic,
            start_date_ms=dates["start_ms"], end_date_ms=dates["end_ms"],
        )
        if draft.get("code") != 200:
            print_fail(f"暂存失败: {draft}")
            return False
        print_ok("草稿暂存")

        # 提交
        drafts = self.client.query_drafts()
        draft_id = drafts["data"]["all"][0]["draftOrderId"]
        print_info("draftOrderId", draft_id)

        submit = self.client.submit_travel_apply(
            draft_order_id=draft_id, apply_user=apply_user,
            pay_company=pay_company, reason=REASON,
            travel_user_no=APPLY_USER_NO, travel_user_name=APPLY_USER_NAME,
            traffic=traffic,
            start_date_ms=dates["start_ms"], end_date_ms=dates["end_ms"],
        )
        if submit.get("code") != 200:
            print_fail(f"提交失败: {submit}")
            return False

        self.bill_no = submit["data"]
        if not isinstance(self.bill_no, str) or not self.bill_no.startswith("TRAP"):
            print_fail(f"billNo 异常: {self.bill_no}")
            return False

        print_ok(f"提交成功")
        print_info("billNo", self.bill_no)
        return True

    # ── Step 2: 查 procInsId ────────────────────────────

    def get_proc_ins_id(self) -> bool:
        """DB 查流程实例 ID"""
        print_bar()
        print("  Step 2: DB 查询流程实例 ID")
        print_bar()

        time.sleep(1)  # 等 DB 写入
        self.proc_ins_id = self.db.get_proc_ins_id(self.bill_no)
        if not self.proc_ins_id:
            print_fail(f"billNo={self.bill_no} 未在 ext_ud_instance_order_form 中找到")
            return False

        print_ok()
        print_info("procInsId", self.proc_ins_id)
        return True

    # ── 查询当前节点审批人（带重试）────────────────────

    def _fetch_current_approvers(self) -> list[dict]:
        """
        用申请人 client 查询当前节点的审批人列表。
        带延迟 + 重试：每次查询前先等 2s，避免工作流引擎&飞书同步尚未完成。
        返回空列表表示没有待审批节点（流程已结束）。
        """
        for attempt in range(RETRY_MAX_ATTEMPTS):
            # 每次查询前都延迟，给工作流引擎 + 飞书同步留足时间
            if attempt == 0:
                print(f"  ⏳ 等待 {RETRY_INTERVAL_SEC}s（留时间给工作流引擎/飞书同步）...")
            else:
                print(f"  ⏳ 第 {attempt} 次查询审批人为空，{RETRY_INTERVAL_SEC}s 后重试...")
            time.sleep(RETRY_INTERVAL_SEC)

            resp = self.client.get_flow_identity_links(self.proc_ins_id)
            if resp.get("code") != 200:
                print_warn(f"getFlowIdentityLinks 返回: {resp}")
                continue

            links = resp.get("data", [])
            if links:
                return links

        return []

    # ── 重置审批人密码（通过管理后台）─────────────────

    def _compute_admin_sign(self, endpoint: str, body_json: dict) -> dict:
        """计算管理后台 SGW 签名，与 BaseAPI._compute_sign 算法一致"""
        ts = int(time.time() * 1000)
        body_str = json.dumps(body_json, separators=(",", ":"))
        step1 = hashlib.md5(f"{endpoint}{body_str}{self.sgw_salt}".encode()).hexdigest()
        sign = hashlib.md5(f"{step1}{ts}".encode()).hexdigest()
        return {"X-SIGN": sign, "X-TIMESTAMP": str(ts)}

    def _reset_password(self, employee_no: str) -> bool:
        """
        通过管理后台重置员工密码为初始密码（工号）。
        PUT /mg/drp-admin-api/userAccount/regainPassWord
        """
        endpoint = "/mg/drp-admin-api/userAccount/regainPassWord"
        url = f"{self.admin_base_url}{endpoint}"
        body = {"employeeNo": employee_no}
        body_str = json.dumps(body, separators=(",", ":"))
        sign = self._compute_admin_sign(endpoint, body)
        headers = {
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json",
            "X-TOKEN": self.admin_token,
            **sign,
        }

        try:
            resp = raw_requests.put(
                url, data=body_str.encode("utf-8"), headers=headers,
                cookies={"x-token": self.admin_token, "x-pass-pid": "0", "x-csp-uid": "s0000"}, timeout=15,
            )
            data = resp.json()
            if resp.status_code == 200 and data.get("code") in (200, 600):
                print_ok(f"密码重置成功，已恢复为初始密码")
                return True
            print_warn(f"密码重置返回: {data}")
            return False
        except Exception as e:
            print_warn(f"密码重置异常: {e}")
            return False

    # ── 审批人登录（含自动重置）───────────────────────

    def _login_approver(self, staff_code: str, auditor_name: str) -> ECSAuth | None:
        """
        尝试登录审批人：
        1. 依次尝试 APPROVER_PASSWORDS[name] → staff_code → PASSWORD_FALLBACKS
        2. 全部失败则调管理后台重置密码，再用 staff_code 登录
        """
        candidates = [APPROVER_PASSWORDS.get(auditor_name), staff_code] + PASSWORD_FALLBACKS
        candidates = [p for p in candidates if p is not None]

        for pwd in candidates:
            auth = ECSAuth(base_url=self.api_base, sgw_salt=self.sgw_salt)
            resp = auth.login(staff_code, pwd)
            if resp.get("code") in (200, 600):
                return auth
            auth.session.close()

        # ── 全部失败 → 重置密码后重试 ──
        print_warn(f"{auditor_name}({staff_code}) 所有密码尝试失败，通过管理后台重置密码...")
        if not self._reset_password(staff_code):
            return None

        # 重置后用工号作为密码登录
        auth = ECSAuth(base_url=self.api_base, sgw_salt=self.sgw_salt)
        resp = auth.login(staff_code, staff_code)
        if resp.get("code") in (200, 600):
            print_ok(f"重置后 {auditor_name}({staff_code}) 登录成功")
            return auth
        auth.session.close()
        return None

    def _approve_one(self, auditor: dict) -> bool:
        """
        审批一个审批人：
        1. DB 查工号
        2. 审批人登录（尝试多个密码）
        3. 调用 agree 接口
        """
        task_id = auditor.get("taskId")
        auditor_name = auditor.get("userName")
        if not task_id or not auditor_name:
            print_fail(f"审批人信息不完整: {auditor}")
            return False

        # DB 查工号
        staff_code = self.db.get_staff_code_by_name(auditor_name)
        if not staff_code:
            print_fail(f"md_staff 未找到审批人 {auditor_name} 的工号")
            return False

        # 登录审批人
        approver_auth = self._login_approver(staff_code, auditor_name)
        if not approver_auth:
            print_fail(
                f"审批人 {auditor_name}({staff_code}) 登录失败 — "
                f"请在 APPROVER_PASSWORDS 或 PASSWORD_FALLBACKS 中配置正确密码"
            )
            return False

        approver_client = ECSCostClient(
            base_url=self.api_base,
            sgw_salt=self.sgw_salt,
        )
        approver_client.session = approver_auth.session

        # 审批同意
        agree_resp = approver_client.agree_flow(
            bill_no=self.bill_no,
            task_id=task_id,
            workflow_instance_id=self.proc_ins_id,
            comment="同意（自动审批）",
        )
        if agree_resp.get("code") != 200:
            print_fail(f"{auditor_name} 审批失败: {agree_resp}")
            return False

        print_ok(f"{auditor_name}({staff_code}) → 审批通过")
        return True

    # ── Step 3: 审批循环 ────────────────────────────────

    def approval_loop(self) -> bool:
        """
        逐节点审批直到流程结束。
        每轮: 查询当前审批人 → 逐个审批 → 等待下一节点。
        当 getFlowIdentityLinks 返回空列表时结束。
        """
        print_bar()
        print("  Step 3: 审批循环（逐节点推进）")
        print_bar()

        for round_num in range(1, MAX_APPROVAL_ROUNDS + 1):
            print_step(round_num, "查询当前节点审批人")

            links = self._fetch_current_approvers()
            if not links:
                print(f"\n  🎯 getFlowIdentityLinks 返回空 — 全部审批节点已完成！")
                print_info("总审批轮数", round_num - 1)
                return True

            # 打印当前节点审批人
            print(f"  📋 当前节点共 {len(links)} 个审批人:")
            for i, link in enumerate(links):
                name = link.get("userName", "?")
                tid = link.get("taskId", "?")
                print(f"       {i+1}. {name}  (taskId: {tid})")

            # 逐个审批
            for link in links:
                auditor_name = link.get("userName", "?")
                if not self._approve_one(link):
                    print_fail(f"审批 {auditor_name} 失败，流程中断")
                    return False

                self.approval_log.append({
                    "round": round_num,
                    "name": auditor_name,
                    "taskId": link.get("taskId"),
                })

            # ─ 审批人已全部通过，进入下一轮（下一轮 _fetch_current_approvers 会自动延迟）

        # 达到最大轮数
        print_fail(f"达到最大轮数 {MAX_APPROVAL_ROUNDS}，流程可能未完全结束")
        return False

    # ── 汇总 ────────────────────────────────────────────

    def print_summary(self, success: bool):
        """打印流程汇总"""
        print("\n" + "=" * 60)
        print("  流程汇总")
        print("=" * 60)
        print_info("billNo", self.bill_no or "未生成")
        print_info("procInsId", self.proc_ins_id or "未获取")

        if self.approval_log:
            print(f"\n  审批链路 ({len(self.approval_log)} 次审批):")
            for i, entry in enumerate(self.approval_log):
                print(f"     {i+1}. 第{entry['round']}轮 → {entry['name']}")

        status = "✅ 通过" if success else "❌ 失败"
        print(f"\n  结果: {status}")
        print("=" * 60)

    # ── 主入口 ──────────────────────────────────────────

    def run(self):
        """执行完整流程"""
        print("\n" + "=" * 60)
        print("  差旅申请 → 逐节点审批 全链路自动化")
        print("=" * 60)

        success = False
        try:
            if not self.submit_apply():
                return False
            if not self.get_proc_ins_id():
                return False
            if not self.approval_loop():
                return False

            success = True
            return True

        finally:
            self.print_summary(success)
            # 清理
            self.auth.session = None


def main():
    runner = TravelApprovalRunner()
    success = runner.run()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
