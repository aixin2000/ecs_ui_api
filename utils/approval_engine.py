"""
通用审批引擎 — 给定 billNo，自动逐节点审批直到流程结束。
    from utils.approval_engine import ApprovalEngine
    engine = ApprovalEngine()
    engine.auto_approve("TRAP20260603000020")
"""

import hashlib
import json
import time

import requests as raw_requests

from api.auth import ECSAuth
from api.ecs_client import ECSCostClient
from config.config import Config
from utils.db_helper import DBHelper

DEFAULT_QUERY_USER_NO = "229876"
DEFAULT_QUERY_USER_PWD = "229876"
MAX_APPROVAL_ROUNDS = 20
RETRY_INTERVAL_SEC = 2
RETRY_MAX_ATTEMPTS = 8

ADMIN_BASE_URL = "https://uat-admin-drp.mg-pen.com"
ADMIN_TOKEN = "ac9b944ce6334b11afebaa43badde417"
ADMIN_COOKIES = {"x-token": ADMIN_TOKEN, "x-pass-pid": "0", "x-csp-uid": "s0000"}

TRANSFER_TARGET = {
    "userId": "10010000000187",
    "userName": "艾鑫",
    "userCode": "229876",
}
TRANSFER_TARGET_PWD = "229876"

APPROVER_PASSWORDS = {"李威友": "215107"}
PASSWORD_FALLBACKS = ["123456", "a123456"]
FINANCIAL_INSPECTION_KEYWORDS = ["财务稽核", "稽核"]


def _is_financial_inspection(link: dict) -> bool:
    for field in ("auditorType", "activityName", "taskName", "nodeName", "activityId"):
        value = link.get(field, "")
        if isinstance(value, str):
            for kw in FINANCIAL_INSPECTION_KEYWORDS:
                if kw in value:
                    return True
    return False


class ApprovalEngine:

    def __init__(
        self,
        approver_passwords: dict = None,
        password_fallbacks: list = None,
        max_rounds: int = MAX_APPROVAL_ROUNDS,
        retry_interval: int = RETRY_INTERVAL_SEC,
        retry_max_attempts: int = RETRY_MAX_ATTEMPTS,
        verbose: bool = True,
    ):
        env = Config.get()
        self.api_base = env.api_base
        self.sgw_salt = Config.SGW_SALT

        self.approver_passwords = approver_passwords or APPROVER_PASSWORDS
        self.password_fallbacks = password_fallbacks or PASSWORD_FALLBACKS
        self.max_rounds = max_rounds
        self.retry_interval = retry_interval
        self.retry_max_attempts = retry_max_attempts
        self.verbose = verbose
        self.db = DBHelper()

        self.bill_no: str | None = None
        self.proc_ins_id: str | None = None
        self.approval_log: list[dict] = []
        self._batch_mode: bool = False
        self._last_error: str = ""
        self._bill_vars: dict = {}  # 缓存：{feeTypeCode, reimburseTypeCode, orderType, procDefKey}

    # ── 主入口 ────────────────────────────────────────

    def auto_approve(
        self,
        bill_no: str,
        query_user_no: str = DEFAULT_QUERY_USER_NO,
        query_user_pwd: str = DEFAULT_QUERY_USER_PWD,
    ) -> bool:
        self.bill_no = bill_no
        self.approval_log = []
        self._last_error = ""
        self._bill_vars = {}

        if not self._batch_mode:
            print(f"\n{'=' * 55}")
            print(f"  审批单号: {bill_no}")
            print(f"  查询用户: {query_user_no}")
            print(f"{'=' * 55}")

        query_auth = None
        try:
            # Step 1: 登录查询用户
            print(f"\n  [Step 1] 登录查询用户 {query_user_no} ...")
            query_auth = ECSAuth(base_url=self.api_base, sgw_salt=self.sgw_salt)
            login_resp = query_auth.login(query_user_no, query_user_pwd)
            if login_resp.get("code") not in (200, 600):
                self._last_error = f"查询用户登录失败: {json.dumps(login_resp, ensure_ascii=False)}"
                print(f"  ❌ {self._last_error}")
                return False
            print(f"  ✅ 查询用户 {query_user_no} 登录成功")

            query_client = ECSCostClient(base_url=self.api_base, sgw_salt=self.sgw_salt)
            query_client.session = query_auth.session

            # Step 2: DB 查 procInsId
            print(f"\n  [Step 2] DB 查询 procInsId ...")
            time.sleep(1)
            self.proc_ins_id = self.db.get_proc_ins_id(self.bill_no)
            if not self.proc_ins_id:
                self._last_error = f"billNo={self.bill_no} 在 ext_ud_instance_order_form 中未找到"
                print(f"  ❌ {self._last_error}")
                return False
            print(f"  ✅ procInsId = {self.proc_ins_id}")

            # Step 3: 审批循环
            print(f"\n  [Step 3] 开始审批循环（最多 {self.max_rounds} 轮）...")
            if not self._approval_loop(query_client):
                return False

            return True

        except Exception as e:
            self._last_error = f"异常: {type(e).__name__}: {e}"
            print(f"  ❌ {self._last_error}")
            return False
        finally:
            if query_auth:
                query_auth.session = None

    # ── 批量审批 ──────────────────────────────────────

    def auto_approve_batch(
        self, bills: list,
        default_user_no: str = DEFAULT_QUERY_USER_NO,
        default_user_pwd: str = DEFAULT_QUERY_USER_PWD,
    ) -> dict:
        self._batch_mode = True
        try:
            return self._do_batch(bills, default_user_no, default_user_pwd)
        finally:
            self._batch_mode = False

    def _do_batch(self, bills, default_user_no, default_user_pwd) -> dict:
        results = []
        total = len(bills)
        t0 = time.time()

        print(f"\n{'=' * 55}")
        print(f"  批量审批 | 共 {total} 个单号")
        print(f"{'=' * 55}")

        for idx, bill in enumerate(bills):
            if isinstance(bill, str):
                bill_no, user_no, user_pwd = bill, default_user_no, default_user_pwd
            elif isinstance(bill, dict):
                bill_no = bill.get("billNo")
                user_no = bill.get("queryUser", default_user_no)
                user_pwd = bill.get("queryPwd", default_user_pwd)
            else:
                results.append({"billNo": str(bill), "success": False, "error": "格式错误"})
                continue

            print(f"\n  [{idx + 1}/{total}] {bill_no}  (查询用户: {user_no})")

            self.bill_no = None
            self.proc_ins_id = None
            self.approval_log = []
            self._bill_vars = {}

            t1 = time.time()
            success = self.auto_approve(bill_no, query_user_no=user_no, query_user_pwd=user_pwd)
            elapsed = round(time.time() - t1, 1)

            results.append({
                "billNo": bill_no,
                "success": success,
                "rounds": len(set(e["round"] for e in self.approval_log)) if self.approval_log else 0,
                "approvals": len(self.approval_log),
                "elapsed": elapsed,
                "error": self._last_error if not success else None,
            })

        print(f"\n{'=' * 55}")
        print(f"  📊 批量审批汇总")
        print(f"{'=' * 55}")
        print(f"  {'单号':<24} {'结果':<6} {'轮数':<4} {'审批':<4} {'耗时':<6}")
        print(f"  {'-' * 44}")
        for r in results:
            status = "✅" if r["success"] else "❌"
            print(f"  {r['billNo']:<24} {status:<6} {r['rounds']:<4} {r['approvals']:<4} {r['elapsed']}s")
            if r.get("error"):
                print(f"    → 原因: {r['error']}")

        ok = sum(1 for r in results if r["success"])
        fail = total - ok
        total_elapsed = round(time.time() - t0, 1)
        print(f"  {'-' * 44}")
        print(f"  共 {total} | ✅ {ok} | ❌ {fail} | 总耗时 {total_elapsed}s")
        print(f"{'=' * 55}")

        return {"total": total, "success": ok, "failed": fail, "elapsed": total_elapsed, "details": results}

    # ── 审批循环 ──────────────────────────────────────

    def _approval_loop(self, query_client: ECSCostClient) -> bool:
        for round_num in range(1, self.max_rounds + 1):
            print(f"\n  ── 第 {round_num} 轮: 查询当前审批人 ──")
            links = self._fetch_current_approvers(query_client)
            if not links:
                print(f"  🎯 流程结束 — 共 {round_num - 1} 轮审批")
                return True

            # 按 taskId 分组：同 taskId = 并行审批，只需一人通过
            task_groups: dict[str, list[dict]] = {}
            for link in links:
                tid = link.get("taskId", "?")
                task_groups.setdefault(tid, []).append(link)

            parallel_tasks = sum(1 for g in task_groups.values() if len(g) > 1)
            if parallel_tasks:
                print(f"  📌 {parallel_tasks} 个并行审批节点（同一 taskId 只需一人通过）")

            task_index = 0
            for tid, group in task_groups.items():
                task_index += 1
                is_parallel = len(group) > 1

                if is_parallel:
                    names = [l.get("userName", "?") for l in group]
                    node_type = "财务稽核" if _is_financial_inspection(group[0]) else "普通"
                    print(f"  [{task_index}] 并行节点 [{node_type}] taskId={tid}: {', '.join(names)}")

                approved = False
                last_resp = None
                for link in group:
                    name = link.get("userName", "?")
                    if not is_parallel:
                        node_type = "财务稽核" if _is_financial_inspection(link) else "普通"
                        print(f"    [{task_index}] {name} [{node_type}]  taskId={tid}")

                    if self._approve_one(link):
                        approved = True
                        self.approval_log.append({
                            "round": round_num, "name": name,
                            "taskId": tid,
                            "isFinancialInspection": _is_financial_inspection(link),
                            "transferred": not self.db.get_staff_code_by_name(name),
                        })
                        if is_parallel:
                            print(f"  ✅ 并行节点 → {name} 审批通过（跳过其余 {len(group) - 1} 人）")
                            break
                if not approved:
                    first_name = group[0].get("userName", "?")
                    self._last_error = f"第{round_num}轮审批人 {first_name} 审批失败"
                    print(f"  ❌ {self._last_error}")
                    return False

        self._last_error = f"达到最大轮数 {self.max_rounds}，流程未结束"
        print(f"  ❌ {self._last_error}")
        return False

    # ── 查询审批人（带延迟 + 重试）─────────────────────

    def _fetch_current_approvers(self, query_client: ECSCostClient) -> list[dict]:
        for attempt in range(self.retry_max_attempts):
            print(f"  ⏳ 等待 {self.retry_interval}s ...")
            time.sleep(self.retry_interval)

            resp = query_client.get_flow_identity_links(self.proc_ins_id)
            if resp.get("code") != 200:
                print(f"  ⚠️ getFlowIdentityLinks 异常: code={resp.get('code')}, msg={resp.get('msg')}")
                continue

            links = resp.get("data", [])
            if links:
                return links

            if attempt < self.retry_max_attempts - 1:
                print(f"  ⏳ 审批人列表为空，{self.retry_interval}s 后重试 ... (attempt {attempt + 1}/{self.retry_max_attempts})")

        print(f"  ⚠️ 重试 {self.retry_max_attempts} 次后审批人仍为空")
        return []

    # ── 单个审批 ──────────────────────────────────────

    def _load_bill_vars(self):
        """从 DB 读取 bill 的 feeTypeCode / reimburseTypeCode，缓存并返回"""
        if not self._bill_vars and self.bill_no:
            self._bill_vars = self.db.get_bill_variables(self.bill_no) or {}
            if self._bill_vars:
                print(f"  📋 单据参数: feeTypeCode={self._bill_vars.get('feeTypeCode')}, "
                      f"reimburseTypeCode={self._bill_vars.get('reimburseTypeCode')}, "
                      f"orderType={self._bill_vars.get('orderType')}, "
                      f"procDefKey={self._bill_vars.get('procDefKey')}")
        return self._bill_vars

    def _approve_one(self, link: dict) -> bool:
        task_id = link.get("taskId")
        auditor_name = link.get("userName")
        if not task_id or not auditor_name:
            print(f"  ❌ 审批人信息不完整: {json.dumps(link, ensure_ascii=False)}")
            return False

        is_finance = _is_financial_inspection(link)
        node_label = "财务稽核" if is_finance else "普通审批"

        staff_code = self.db.get_staff_code_by_name(auditor_name)
        if not staff_code:
            return self._transfer_and_approve(
                link, f"md_staff 未找到 {auditor_name}"
            )

        print(f"  → {auditor_name}({staff_code}) [{node_label}]")

        approver_auth = self._login_approver(staff_code, auditor_name)
        if not approver_auth:
            return self._transfer_and_approve(
                link, f"{auditor_name}({staff_code}) 登录失败"
            )

        approver_client = ECSCostClient(base_url=self.api_base, sgw_salt=self.sgw_salt)
        approver_client.session = approver_auth.session

        bv = self._load_bill_vars()
        reimburse_type = bv.get("reimburseTypeCode", "")

        for attempt in range(3):
            if is_finance:
                if reimburse_type == "CCSQ":
                    resp = approver_client.financial_inspection(
                        bill_no=self.bill_no, task_id=task_id, comment="同意（自动审批）",
                    )
                else:
                    resp = approver_client.agree_flow(
                        bill_no=self.bill_no, task_id=task_id,
                        workflow_instance_id=self.proc_ins_id, comment="同意（自动审批）",
                        fee_type_code=bv.get("feeTypeCode") or "FL001",
                        reimburse_type_code=reimburse_type or "ZDBX",
                    )
            else:
                fee_code = bv.get("feeTypeCode") or "FL001"
                rmb_code = reimburse_type or bv.get("reimburseTypeCode") or "CCSQ"
                resp = approver_client.agree_flow(
                    bill_no=self.bill_no, task_id=task_id,
                    workflow_instance_id=self.proc_ins_id, comment="同意（自动审批）",
                    fee_type_code=fee_code,
                    reimburse_type_code=rmb_code,
                )

            if resp.get("code") == 200:
                print(f"  ✅ {auditor_name} → {node_label} 通过")
                return True

            msg = resp.get("msg", "")

            # RPC/登录态类错误 → 重新登录重试
            if ("登陆人为空" in msg or "RPC" in msg or "登录" in msg):
                if attempt < 2:
                    print(f"  ⚠️ {node_label} RPC异常，重新登录重试 ... (attempt {attempt + 1}/3)")
                    time.sleep(2)
                    approver_auth = self._login_approver(staff_code, auditor_name)
                    if approver_auth:
                        approver_client = ECSCostClient(base_url=self.api_base, sgw_salt=self.sgw_salt)
                        approver_client.session = approver_auth.session
                    continue
                # 重试3次仍失败 → 转办
                return self._transfer_and_approve(
                    link, f"{auditor_name}({staff_code}) {node_label} RPC异常（重试3次）"
                )

            # 其他错误直接返回失败（不转办，可能是业务逻辑错误）
            print(f"  ❌ {node_label} 失败: {json.dumps(resp, ensure_ascii=False)}")
            return False

        print(f"  ❌ {node_label} 重试3次均失败")
        return False

    # ── 审批人登录 ────────────────────────────────────

    def _login_approver(self, staff_code: str, auditor_name: str):
        candidates = [self.approver_passwords.get(auditor_name), staff_code] + self.password_fallbacks
        candidates = [p for p in candidates if p is not None]

        for pwd in candidates:
            auth = ECSAuth(base_url=self.api_base, sgw_salt=self.sgw_salt)
            resp = auth.login(staff_code, pwd)
            if resp.get("code") in (200, 600):
                return auth
            auth.session.close()

        print(f"  ⚠️ {auditor_name}({staff_code}) 密码尝试失败，通过管理后台重置 ...")
        if not self._reset_password(staff_code):
            return None

        auth = ECSAuth(base_url=self.api_base, sgw_salt=self.sgw_salt)
        resp = auth.login(staff_code, staff_code)
        if resp.get("code") in (200, 600):
            print(f"  ✅ 重置后 {auditor_name}({staff_code}) 登录成功")
            return auth
        auth.session.close()
        return None

    # ── 密码重置 ──────────────────────────────────────

    def _reset_password(self, employee_no: str) -> bool:
        endpoint = "/mg/drp-admin-api/userAccount/regainPassWord"
        url = f"{ADMIN_BASE_URL}{endpoint}"
        body = {"employeeNo": employee_no}

        ts = int(time.time() * 1000)
        body_str = json.dumps(body, separators=(",", ":"))
        step1 = hashlib.md5(f"{endpoint}{body_str}{self.sgw_salt}".encode()).hexdigest()
        sign = hashlib.md5(f"{step1}{ts}".encode()).hexdigest()

        headers = {
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json",
            "X-TOKEN": ADMIN_TOKEN,
            "X-SIGN": sign,
            "X-TIMESTAMP": str(ts),
        }
        try:
            resp = raw_requests.put(url, json=body, headers=headers, cookies=ADMIN_COOKIES, timeout=15)
            data = resp.json()
            if resp.status_code == 200 and data.get("code") in (200, 600):
                print(f"  ✅ 密码已重置为工号")
                return True
            print(f"  ⚠️ 重置失败: {json.dumps(data, ensure_ascii=False)}")
            return False
        except Exception as e:
            print(f"  ⚠️ 重置异常: {type(e).__name__}: {e}")
            return False

    # ── 转办 ──────────────────────────────────────────

    def _transfer_task(self, task_id: str, audit_user_id: str) -> bool:
        """通过管理后台将任务转办给 {TRANSFER_TARGET['userName']}"""
        endpoint = "/mg/workflow-api/task/transfer"
        url = f"{ADMIN_BASE_URL}{endpoint}"
        body = {
            "taskId": task_id,
            "transferUsers": [TRANSFER_TARGET],
            "comment": "自动转办（原审批人异常）",
            "auditUser": {"userId": audit_user_id},
        }

        ts = int(time.time() * 1000)
        body_str = json.dumps(body, separators=(",", ":"), ensure_ascii=False)
        step1 = hashlib.md5(f"{endpoint}{body_str}{self.sgw_salt}".encode()).hexdigest()
        sign = hashlib.md5(f"{step1}{ts}".encode()).hexdigest()

        headers = {
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json",
            "X-TOKEN": ADMIN_TOKEN,
            "X-SIGN": sign,
            "X-TIMESTAMP": str(ts),
        }
        try:
            resp = raw_requests.post(url, data=body_str.encode("utf-8"), headers=headers,
                                     cookies=ADMIN_COOKIES, timeout=15)
            data = resp.json()
            if resp.status_code == 200 and data.get("code") in (200, 600):
                print(f"  ✅ 转办成功 → {TRANSFER_TARGET['userName']}({TRANSFER_TARGET['userCode']})")
                return True
            print(f"  ⚠️ 转办失败: {json.dumps(data, ensure_ascii=False)}")
            return False
        except Exception as e:
            print(f"  ⚠️ 转办异常: {type(e).__name__}: {e}")
            return False

    def _transfer_and_approve(self, link: dict, fail_reason: str) -> bool:
        """转办给 229876 并代为审批"""
        task_id = link.get("taskId", "")
        audit_user_id = link.get("userId", "")
        auditor_name = link.get("userName", "?")

        if not task_id or not audit_user_id:
            print(f"  ❌ 转办信息不完整: taskId={task_id}, auditUserId={audit_user_id}")
            return False

        print(f"  🔄 {fail_reason} → 转办给 {TRANSFER_TARGET['userName']} ...")

        if not self._transfer_task(task_id, audit_user_id):
            return False

        # 转办后登录 229876 审批
        time.sleep(2)
        auth = ECSAuth(base_url=self.api_base, sgw_salt=self.sgw_salt)
        resp = auth.login(TRANSFER_TARGET["userCode"], TRANSFER_TARGET_PWD)
        if resp.get("code") not in (200, 600):
            print(f"  ❌ 转办后 {TRANSFER_TARGET['userName']} 登录失败: {json.dumps(resp, ensure_ascii=False)}")
            return False

        client = ECSCostClient(base_url=self.api_base, sgw_salt=self.sgw_salt)
        client.session = auth.session

        bv = self._load_bill_vars()
        is_finance = _is_financial_inspection(link)
        reimburse_type = bv.get("reimburseTypeCode", "")

        if is_finance:
            if reimburse_type == "CCSQ":
                resp = client.financial_inspection(
                    bill_no=self.bill_no, task_id=task_id, comment="同意（转办后自动审批）",
                )
            else:
                resp = client.agree_flow(
                    bill_no=self.bill_no, task_id=task_id,
                    workflow_instance_id=self.proc_ins_id, comment="同意（转办后自动审批）",
                    fee_type_code=bv.get("feeTypeCode") or "FL001",
                    reimburse_type_code=reimburse_type or "ZDBX",
                )
        else:
            fee_code = bv.get("feeTypeCode") or "FL001"
            rmb_code = reimburse_type or bv.get("reimburseTypeCode") or "CCSQ"
            resp = client.agree_flow(
                bill_no=self.bill_no, task_id=task_id,
                workflow_instance_id=self.proc_ins_id, comment="同意（转办后自动审批）",
                fee_type_code=fee_code,
                reimburse_type_code=rmb_code,
            )

        if resp.get("code") == 200:
            print(f"  ✅ 转办后 {TRANSFER_TARGET['userName']} 审批通过")
            return True

        print(f"  ❌ 转办后审批失败: {json.dumps(resp, ensure_ascii=False)}")
        return False
