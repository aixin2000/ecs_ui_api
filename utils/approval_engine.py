"""
通用审批引擎 — 给定 billNo，自动逐节点审批直到流程结束。
    from utils.approval_engine import ApprovalEngine
    engine = ApprovalEngine()
    engine.auto_approve("TRAP20260603000020")
"""

import hashlib
import json
import threading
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

# 默认 admin 配置（实例属性的 fallback）
_DEFAULT_ADMIN_BASE_URL = "https://uat-admin-drp.mg-pen.com"
# 不再硬编码 token，改为动态登录获取
# 若 _admin_refresh_token 失败，engine 初始化时会打印警告并继续（admin 操作会失败而不是静默用错 token）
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
        db: DBHelper = None,
        # ── 环境配置（全部通过构造参数注入，不再依赖 Config.get()）───
        api_base: str = None,
        sgw_salt: str = None,
        admin_base_url: str = None,
        admin_token: str = None,
        admin_credentials: dict = None,
        # ── 取消信号 ──
        cancel_event: threading.Event = None,
    ):
        # api_base / sgw_salt：优先参数 > Config 默认值
        self.api_base = api_base or Config.get().api_base
        self.sgw_salt = sgw_salt or Config.SGW_SALT

        # admin 配置：优先参数 > 动态登录获取 > None（无 token 时 admin 操作会报错提示）
        self.admin_base_url = admin_base_url or _DEFAULT_ADMIN_BASE_URL
        self.admin_token = admin_token  # 不 fallback 硬编码，留 None 让后续操作报明确错误

        self.approver_passwords = approver_passwords or APPROVER_PASSWORDS
        self.password_fallbacks = password_fallbacks or PASSWORD_FALLBACKS
        self.max_rounds = max_rounds
        self.retry_interval = retry_interval
        self.retry_max_attempts = retry_max_attempts
        self.verbose = verbose
        self.db = db or DBHelper()

        self.bill_no: str | None = None
        self.proc_ins_id: str | None = None
        self.approval_log: list[dict] = []
        self._batch_mode: bool = False
        self._last_error: str = ""
        self._last_api_error: str = ""  # 最近一次 API 失败详情
        self._bill_vars: dict = {}  # 缓存：{feeTypeCode, reimburseTypeCode, orderType, procDefKey}
        self._stuck_attempts: int = 0  # 卡住节点的挽救尝试次数
        self._cancel_event: threading.Event | None = cancel_event  # 强制终止信号
        # admin 登录凭据：通过 __init__ 根据环境注入（UAT: s0000/@Smg123456, QA: s0000/s123456）
        self._admin_credentials: dict = admin_credentials or {
            "employeeNo": "s0000", "password": "@Smg123456",
        }

        # 动态登录 admin 获取 token（替代硬编码，防过期）
        fresh_token = self._admin_refresh_token()
        if fresh_token:
            self.admin_token = fresh_token

    # ── Admin 登录 ────────────────────────────────────

    def _admin_refresh_token(self, employee_no: str = None, password: str = None) -> str | None:
        """登录管理后台，获取 x-token。优先于硬编码 token，解决 token 过期问题。"""
        if employee_no is None:
            employee_no = self._admin_credentials.get("employeeNo", "229876")
        if password is None:
            password = self._admin_credentials.get("password", "229876")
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
            "X-TOKEN": "",  # 登录接口不需要 token
        }
        try:
            resp = raw_requests.post(
                url, data=body_str.encode("utf-8"), headers=headers, timeout=15,
            )
            data = resp.json()
            if data.get("code") in (200, 600):
                token = resp.cookies.get("x-token") or data.get("data", {}).get("token", "")
                print(f"  🔑 Admin 登录成功: {employee_no} @ {self.admin_base_url} (x-rid: {resp.headers.get('x-rid', 'N/A')})")
                return token
            x_rid = resp.headers.get("x-rid", "N/A")
            print(f"  ⚠️ Admin 登录失败 [HTTP {resp.status_code}]: "
                  f"code={data.get('code')}, msg={data.get('msg', data.get('message', ''))} "
                  f"(x-rid: {x_rid})")
            return None
        except Exception as e:
            print(f"  ⚠️ Admin 登录异常 @ {self.admin_base_url}: {type(e).__name__}: {e}")
            return None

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
        self._stuck_attempts = 0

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
                self._last_error = f"billNo={self.bill_no} 在 ext_ud_instance_order_form 中未找到，请确认当前流程单号和所选环境是否一致"
                print(f"  ❌ {self._last_error}")
                return False
            print(f"  ✅ procInsId = {self.proc_ins_id}")

            # Step 2.5: 检查流程是否已结束（当前节点=结束 → 无需重复审批）
            if self.db.is_instance_completed(self.proc_ins_id):
                print(f"  🎯 {self.bill_no} 已审批完成（当前审批节点=结束），无需重复审批")
                return True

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
                bill_no = bill
                candidates = None
                user_no = default_user_no
                user_pwd = default_user_pwd
            elif isinstance(bill, dict):
                bill_no = bill.get("billNo")
                candidates = bill.get("candidates")
                user_no = bill.get("queryUser", default_user_no)
                user_pwd = bill.get("queryPwd", default_user_pwd)
                user_name = bill.get("queryUserName", user_no)
            else:
                results.append({"billNo": str(bill), "success": False, "error": "格式错误"})
                continue

            # 检测取消信号
            if self._cancel_event and self._cancel_event.is_set():
                self._last_error = "用户手动终止"
                print(f"  ⚠️ 检测到取消信号，终止批量审批")
                results.append({
                    "billNo": bill_no,
                    "success": False,
                    "error": self._last_error,
                })
                break

            # ── 带候选人回退的审批执行 ──
            if candidates:
                self._try_candidates(idx, total, bill_no, candidates, results)
            else:
                result = self._run_single_bill(idx, total, bill_no, user_no, user_pwd, user_name)
                results.append(result)

        print(f"\n{'=' * 55}")
        print(f"  📊 批量审批汇总")
        print(f"{'=' * 55}")
        print(f"  {'单号':<22} {'用户':<18} {'结果':<6} {'轮数':<4} {'审批':<4} {'耗时':<6}")
        print(f"  {'-' * 60}")
        for r in results:
            status = "✅" if r["success"] else "❌"
            user_tag = r.get("queryUserName") or r.get("queryUser") or ""
            print(f"  {r['billNo']:<22} {user_tag:<18} {status:<6} {r['rounds']:<4} {r['approvals']:<4} {r['elapsed']}s")
            if r.get("error"):
                print(f"    → 原因: {r['error']}")

        ok = sum(1 for r in results if r["success"])
        fail = total - ok
        total_elapsed = round(time.time() - t0, 1)
        print(f"  {'-' * 44}")
        print(f"  共 {total} | ✅ {ok} | ❌ {fail} | 总耗时 {total_elapsed}s")
        print(f"{'=' * 55}")

        return {"total": total, "success": ok, "failed": fail, "elapsed": total_elapsed, "details": results}

    # ── 候选人回退执行 ──
    def _run_single_bill(self, idx, total, bill_no, user_no, user_pwd, user_label):
        """执行单个 bill 的一次审批尝试，返回结果 dict（不追加到 results）"""
        print(f"\n  [{idx + 1}/{total}] {bill_no}  (查询用户: {user_label})")

        self.bill_no = None
        self.proc_ins_id = None
        self.approval_log = []
        self._bill_vars = {}

        t1 = time.time()
        success = self.auto_approve(bill_no, query_user_no=user_no, query_user_pwd=user_pwd)
        elapsed = round(time.time() - t1, 1)

        return {
            "billNo": bill_no,
            "queryUser": user_no,
            "queryUserName": user_label,
            "success": success,
            "rounds": len(set(e["round"] for e in self.approval_log)) if self.approval_log else 0,
            "approvals": len(self.approval_log),
            "elapsed": elapsed,
            "error": self._last_error if not success else None,
        }

    def _try_candidates(self, idx, total, bill_no, candidates, results):
        """逐个尝试候选所属人，第一个成功即追加到 results 并停止"""
        for i, cand in enumerate(candidates):
            if self._cancel_event and self._cancel_event.is_set():
                results.append({
                    "billNo": bill_no,
                    "success": False,
                    "error": "用户手动终止",
                })
                return

            code = cand["code"]
            label = f'{cand.get("name", code)}/{code} [{i+1}/{len(candidates)}]'
            result = self._run_single_bill(idx, total, bill_no, code, code, label)
            if result["success"]:
                results.append(result)
                return  # 第一个成功的候选人搞定

        # 所有候选人都失败 → 追加最后一次的结果
        results.append(result)

    def _approval_loop(self, query_client: ECSCostClient) -> bool:
        for round_num in range(1, self.max_rounds + 1):
            # 检测取消信号
            if self._cancel_event and self._cancel_event.is_set():
                self._last_error = "用户手动终止"
                print(f"  ⚠️ 检测到取消信号，终止审批循环")
                return False

            # ── 每轮开始先检查流程是否已结束 ──
            if self.proc_ins_id and self.db.is_instance_completed(self.proc_ins_id):
                print(f"  🎯 第 {round_num} 轮检测到流程已结束（act_ru_task 无活动任务），判定为审批完成 ✅")
                return True

            print(f"\n  ── 第 {round_num} 轮: 查询当前审批人 ──")
            links = self._fetch_current_approvers(query_client)
            if not links:
                # ── 尝试挽救卡住的任务（非结束节点无办理人）────
                if self._stuck_attempts < 3:
                    stuck_tasks = self._query_stuck_tasks()

                    # ── admin API 没查到 → DB 兜底查询 act_ru_task ──
                    if not stuck_tasks and self.proc_ins_id:
                        db_tasks = self.db.get_active_tasks(self.proc_ins_id)
                        if not db_tasks:
                            # act_ru_task 无记录 = 流程已结束
                            print(f"  🎯 第 {round_num} 轮 DB 确认无活动任务，流程已结束，判定为审批完成 ✅")
                            return True
                        no_assignee = [t for t in db_tasks if not t.get("assignee_")]
                        if no_assignee:
                            print(f"  🔍 DB 直查发现 {len(no_assignee)} 个无办理人的活动任务")
                            for t in no_assignee:
                                stuck_tasks.append({
                                    "processId": self.proc_ins_id,
                                    "taskId": str(t["id_"]),
                                    "taskDefKey": t.get("task_def_key_", ""),
                                    "taskDefName": t.get("name_", "") or t.get("task_def_key_", "未知"),
                                })
                        elif db_tasks:
                            # 有任务但都有 assignee —— 可能是刚分配还没同步到 getFlowIdentityLinks
                            assignees = [t.get("assignee_", "?") for t in db_tasks]
                            print(f"  ℹ️ DB 中有 {len(db_tasks)} 个活动任务 (assignee: {assignees})，等待同步 ...")

                    if stuck_tasks:
                        target_user = [{
                            "userId": TRANSFER_TARGET["userId"],
                            "userCode": TRANSFER_TARGET["userCode"],
                            "userName": TRANSFER_TARGET["userName"],
                        }]
                        rescued = False
                        for st in stuck_tasks:
                            tdn = st.get("taskDefName") or "未知节点"
                            print(f"  🔧 检测到卡住任务 [{tdn}]，尝试增加办理人 ...")
                            if self._add_task_user(
                                process_id=st["processId"],
                                task_id=st["taskId"],
                                task_def_key=st["taskDefKey"],
                                task_def_name=st["taskDefName"],
                                users=target_user,
                            ):
                                rescued = True
                                self.approval_log.append({
                                    "round": round_num,
                                    "name": TRANSFER_TARGET["userName"],
                                    "taskId": st["taskId"],
                                    "action": "unstuck",
                                    "taskDefName": tdn,
                                })
                        if rescued:
                            self._stuck_attempts += 1
                            print(f"  ⏳ 等待工作流引擎分配任务 ...")
                            time.sleep(3)
                            continue  # 重回循环重新查询审批人
                    else:
                        self._stuck_attempts += 1
                        print(f"  ⚠️ 未查到卡住任务（attempt {self._stuck_attempts}/3），admin API 和 DB 均无活动任务")
                # ── 卡住任务挽救失败，无法继续 ──
                self._last_error = (
                    f"审批人列表为空（第{round_num}轮），挽救次数已用尽"
                    if self._stuck_attempts >= 3
                    else f"审批人列表为空（第{round_num}轮），且未找到卡住任务可转办"
                )
                print(f"  ❌ {self._last_error}")
                return False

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
                    detail = f" — {self._last_api_error}" if self._last_api_error else ""
                    self._last_error = f"第{round_num}轮审批人 {first_name} 审批失败{detail}"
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
            x_rid = resp.get("_x_rid", "N/A")
            if resp.get("code") != 200:
                print(f"  ⚠️ getFlowIdentityLinks 异常: code={resp.get('code')}, msg={resp.get('msg')}, x-rid={x_rid}")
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
        self._last_api_error = ""

        if not task_id or not auditor_name:
            self._last_api_error = f"审批人信息不完整: taskId={task_id}, userName={auditor_name}"
            print(f"  ❌ {self._last_api_error}")
            return False

        is_finance = _is_financial_inspection(link)
        node_name = link.get("taskName") or link.get("nodeName") or link.get("activityName") or link.get("auditorType") or ""
        node_label = "财务稽核" if is_finance else (node_name or "普通审批")

        staff_code = self.db.get_staff_code_by_name(auditor_name)
        if not staff_code:
            self._last_api_error = f"md_staff 中未找到 {auditor_name}"
            return self._transfer_and_approve(
                link, self._last_api_error
            )

        # ── 预检：员工无部门 → 转办给 229876 ──
        if not self.db.staff_has_dept(staff_code):
            dept_info = self.db.get_staff_dept_summary(staff_code) or {}
            dept_name = dept_info.get("dept_org_name") or ""
            self._last_api_error = (
                f"{auditor_name}({staff_code}) 无部门（dept_org_name={dept_name!r}）"
            )
            print(f"  ⚠️ {self._last_api_error} → 转办给 {TRANSFER_TARGET['userName']}")
            return self._transfer_and_approve(link, self._last_api_error)

        print(f"  → {auditor_name}({staff_code}) [{node_label}]")

        approver_auth = self._login_approver(staff_code, auditor_name)
        if not approver_auth:
            self._last_api_error = f"{auditor_name}({staff_code}) 登录失败（密码尝试+重置均无效）"
            return self._transfer_and_approve(
                link, self._last_api_error
            )

        approver_client = ECSCostClient(base_url=self.api_base, sgw_salt=self.sgw_salt)
        approver_client.session = approver_auth.session

        bv = self._load_bill_vars()
        reimburse_type = bv.get("reimburseTypeCode", "")

        def _call_approve():
            if is_finance:
                if reimburse_type == "CCSQ":
                    return approver_client.financial_inspection(
                        bill_no=self.bill_no, task_id=task_id, comment="同意（自动审批）",
                    )
                else:
                    return approver_client.agree_flow(
                        bill_no=self.bill_no, task_id=task_id,
                        workflow_instance_id=self.proc_ins_id, comment="同意（自动审批）",
                        fee_type_code=bv.get("feeTypeCode") or "FL001",
                        reimburse_type_code=reimburse_type or "ZDBX",
                    )
            else:
                fee_code = bv.get("feeTypeCode") or "FL001"
                rmb_code = reimburse_type or bv.get("reimburseTypeCode") or "CCSQ"
                return approver_client.agree_flow(
                    bill_no=self.bill_no, task_id=task_id,
                    workflow_instance_id=self.proc_ins_id, comment="同意（自动审批）",
                    fee_type_code=fee_code,
                    reimburse_type_code=rmb_code,
                )

        for attempt in range(3):
            resp = _call_approve()

            x_rid = resp.get("_x_rid", "N/A")

            if resp.get("code") == 200:
                print(f"  ✅ {auditor_name} → {node_label} 通过 (x-rid: {x_rid})")
                return True

            msg = resp.get("msg", "")
            api_detail = f"code={resp.get('code')}, msg={msg}, x-rid={x_rid}"
            data_hint = resp.get("data", "")
            if data_hint and isinstance(data_hint, str) and data_hint != msg:
                api_detail = f"code={resp.get('code')}, msg={msg}, data={data_hint}, x-rid={x_rid}"

            # RPC/登录态类错误 → 重新登录重试
            if ("登陆人为空" in msg or "RPC" in msg or "登录" in msg):
                if attempt < 2:
                    print(f"  ⚠️ {node_label} RPC异常({api_detail})，重新登录重试 ... (attempt {attempt + 1}/3)")
                    time.sleep(2)
                    approver_auth = self._login_approver(staff_code, auditor_name)
                    if approver_auth:
                        approver_client = ECSCostClient(base_url=self.api_base, sgw_salt=self.sgw_salt)
                        approver_client.session = approver_auth.session
                    continue
                # 重试3次仍失败 → 转办
                self._last_api_error = f"{auditor_name}({staff_code}) {node_label} {api_detail}（重试3次）"
                return self._transfer_and_approve(link, self._last_api_error)

            # 任务不存在（candidate 失效/无部门/无 assignee） → 直接转办给 229876
            if resp.get("code") == 4001513 or "任务不存在" in msg:
                self._last_api_error = f"{auditor_name}({staff_code}) {node_label} → {api_detail}（任务不存在，转办）"
                print(f"  ⚠️ {self._last_api_error}")
                return self._transfer_and_approve(link, self._last_api_error)

            # 其他错误：直接返回失败，附带原因
            self._last_api_error = f"{auditor_name}({staff_code}) {node_label} → {api_detail}"
            print(f"  ❌ {self._last_api_error}")
            return False

        self._last_api_error = f"{auditor_name}({staff_code}) {node_label} 重试3次均失败"
        print(f"  ❌ {self._last_api_error}")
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
            print(f"  ❌ 重置失败，无法继续")
            return None

        # ── 重置后再清空邮箱：避免 AD 域校验拦截 ──
        time.sleep(0.5)
        self.db.clear_employee_email(staff_code)

        # 稍等片刻让密码同步生效
        time.sleep(1)
        auth = ECSAuth(base_url=self.api_base, sgw_salt=self.sgw_salt)
        resp = auth.login(staff_code, staff_code)
        if resp.get("code") in (200, 600):
            print(f"  ✅ 重置后 {auditor_name}({staff_code}) 登录成功")
            return auth

        # ── 登录失败：打印完整响应便于排查 ──
        login_detail = json.dumps(resp, ensure_ascii=False)
        print(f"  ❌ 重置后登录失败！API响应: {login_detail[:300]}")
        print(f"  🔍 排查提示: 确认 {self.api_base} 和 {self.admin_base_url} 是否共用同一用户密码表")
        auth.session.close()
        return None

    # ── 密码重置 ──────────────────────────────────────

    def _reset_password(self, employee_no: str) -> bool:
        """重置员工密码为工号（通过管理后台 regainPassWord 接口）。
        每次调用前强制刷新 admin token，防止长时间运行的审批流程中 token 过期。"""

        # 强制刷新 token（不依赖缓存，审批可能跑了很久）
        fresh = self._admin_refresh_token()
        if fresh:
            self.admin_token = fresh
        if not self.admin_token:
            print(f"  ❌ 无法获取 admin_token，跳过密码重置（请检查 admin 凭据在 {self.admin_base_url} 上是否可用）")
            return False

        endpoint = "/mg/drp-admin-api/userAccount/regainPassWord"
        url = f"{self.admin_base_url}{endpoint}"
        body = {
            "employeeNo": employee_no,
            "belongType": "ECS_LOGIN_USERS",
            "callbackType": "ECS",
        }

        def _do_reset() -> tuple:
            ts = int(time.time() * 1000)
            body_str = json.dumps(body, separators=(",", ":"))
            step1 = hashlib.md5(f"{endpoint}{body_str}{self.sgw_salt}".encode()).hexdigest()
            sign = hashlib.md5(f"{step1}{ts}".encode()).hexdigest()
            headers = {
                "Content-Type": "application/json;charset=UTF-8",
                "Accept": "application/json",
                "X-TOKEN": self.admin_token,
                "X-SIGN": sign,
                "X-TIMESTAMP": str(ts),
            }
            resp = raw_requests.put(
                url, data=body_str.encode("utf-8"), headers=headers,
                cookies={"x-token": self.admin_token, "x-pass-pid": "0", "x-csp-uid": "s0000"},
                timeout=15,
            )
            return resp, resp.json()

        def _check_reset_success(resp, data) -> tuple[bool, str]:
            """检查 regainPassWord 是否真的成功了。
            部分场景下 API 返回 code=200 但 data=false 表示实际未重置。"""
            x_rid = resp.headers.get("x-rid", resp.headers.get("X-RID", "N/A"))
            if resp.status_code == 200 and data.get("code") in (200, 600):
                # ── 检查 data 字段：有些 API 用 data=true/false 表示实际结果 ──
                inner_data = data.get("data")
                if inner_data is False:
                    detail = json.dumps(data, ensure_ascii=False)
                    return False, f"API 返回成功但 data=false（实际未重置） (x-rid: {x_rid}) — {detail[:200]}"
                return True, x_rid
            return False, ""
        try:
            resp, data = _do_reset()
            ok, x_rid = _check_reset_success(resp, data)
            if ok:
                # 打印完整响应便于排查
                resp_full = json.dumps(data, ensure_ascii=False)
                if len(resp_full) > 250:
                    resp_full = resp_full[:250] + "..."
                print(f"  ✅ 密码已重置为工号 (x-rid: {x_rid}) | 响应: {resp_full}")
                return True

            # Token 可能已过期，重新登录 admin 后重试一次
            if resp.status_code in (401, 403) or ("token" in str(data).lower() and "invalid" in str(data).lower()):
                print(f"  ⚠️ admin_token 可能已过期，重新登录重试 ...")
                fresh = self._admin_refresh_token()
                if fresh:
                    self.admin_token = fresh
                    resp, data = _do_reset()
                    ok, x_rid = _check_reset_success(resp, data)
                    if ok:
                        print(f"  ✅ 密码已重置为工号 (重试成功, x-rid: {x_rid})")
                        return True

            http_status = resp.status_code
            resp_snippet = json.dumps(data, ensure_ascii=False)
            if len(resp_snippet) > 300:
                resp_snippet = resp_snippet[:300] + "..."
            print(f"  ⚠️ 重置密码失败 [HTTP {http_status}]: {resp_snippet} (x-rid: {x_rid or 'N/A'})")
            return False
        except Exception as e:
            print(f"  ⚠️ 重置密码异常: {type(e).__name__}: {e}")
            return False

    # ── 转办 ──────────────────────────────────────────

    def _transfer_task(self, task_id: str, audit_user_id: str) -> bool:
        """通过管理后台将任务转办给 {TRANSFER_TARGET['userName']}"""
        if not self.admin_token:
            print(f"  ⚠️ admin_token 为空，重新登录 ...")
            fresh = self._admin_refresh_token()
            if fresh:
                self.admin_token = fresh
            if not self.admin_token:
                print(f"  ❌ 无法获取 admin_token，转办失败")
                return False

        endpoint = "/mg/workflow-api/task/transfer"
        url = f"{self.admin_base_url}{endpoint}"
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
            "X-TOKEN": self.admin_token,
            "X-SIGN": sign,
            "X-TIMESTAMP": str(ts),
        }
        try:
            resp = raw_requests.post(
                url, data=body_str.encode("utf-8"), headers=headers,
                cookies={"x-token": self.admin_token, "x-pass-pid": "0", "x-csp-uid": "s0000"},
                timeout=15,
            )
            data = resp.json()
            x_rid = resp.headers.get("x-rid", resp.headers.get("X-RID", "N/A"))
            if resp.status_code == 200 and data.get("code") in (200, 600):
                print(f"  ✅ 转办成功 → {TRANSFER_TARGET['userName']}({TRANSFER_TARGET['userCode']}) (x-rid: {x_rid})")
                return True
            print(f"  ⚠️ 转办失败: {json.dumps(data, ensure_ascii=False)} (x-rid: {x_rid})")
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
            self._last_error = f"转办失败 — 信息不完整: taskId={task_id}, auditUserId={audit_user_id}"
            print(f"  ❌ {self._last_error}")
            return False

        print(f"  🔄 {fail_reason} → 转办给 {TRANSFER_TARGET['userName']} ...")

        if not self._transfer_task(task_id, audit_user_id):
            self._last_error = f"转办失败 — {fail_reason}"
            return False

        # 转办后登录 229876 审批
        time.sleep(2)
        auth = ECSAuth(base_url=self.api_base, sgw_salt=self.sgw_salt)
        resp = auth.login(TRANSFER_TARGET["userCode"], TRANSFER_TARGET_PWD)
        if resp.get("code") not in (200, 600):
            self._last_error = f"转办后 {TRANSFER_TARGET['userName']} 登录失败: code={resp.get('code')}, msg={resp.get('msg')}"
            print(f"  ❌ {self._last_error}")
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
            x_rid = resp.get("_x_rid", "N/A")
            print(f"  ✅ 转办后 {TRANSFER_TARGET['userName']} 审批通过 (x-rid: {x_rid})")
            return True

        self._last_error = f"转办后审批失败: code={resp.get('code')}, msg={resp.get('msg')}, x-rid={resp.get('_x_rid', 'N/A')}"
        print(f"  ❌ {self._last_error}")
        return False

    # ── 卡住节点：查询 & 增加办理人 ─────────────────────

    def _query_stuck_tasks(self) -> list[dict]:
        """
        通过 admin 接口查询当前 billNo 的流程实例，返回卡住的任务列表。
        卡住判断：getFlowIdentityLinks 返回空但流程未结束，任务缺少办理人。

        返回格式: [{"processId": ..., "taskId": ..., "taskDefKey": ..., "taskDefName": ...}, ...]
        返回空列表 = 没有卡住任务（流程真正结束 / 查询失败）
        """
        if not self.admin_token:
            print(f"  ⚠️ admin_token 为空，尝试重新登录 admin ...")
            fresh = self._admin_refresh_token()
            if fresh:
                self.admin_token = fresh
            if not self.admin_token:
                print(f"  ❌ 无法获取 admin_token，跳过卡住任务查询")
                return []
        endpoint = "/mg/workflow-api/extUdInstanceOrderForm/page"
        url = f"{self.admin_base_url}{endpoint}"
        body = {
            "procDefName": None, "instanceName": None,
            "formOrderNo": self.bill_no,
            "startDate": None, "endDate": None,
            "employeeName": None, "initiatorName": None,
            "tenantIds": [], "sortBy": "createTime:desc",
            "currentState": None, "page": 1, "size": 20,
        }

        ts = int(time.time() * 1000)
        body_str = json.dumps(body, separators=(",", ":"))
        step1 = hashlib.md5(f"{endpoint}{body_str}{self.sgw_salt}".encode()).hexdigest()
        sign = hashlib.md5(f"{step1}{ts}".encode()).hexdigest()

        headers = {
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json",
            "X-TOKEN": self.admin_token or "",
            "X-SIGN": sign,
            "X-TIMESTAMP": str(ts),
        }
        try:
            resp = raw_requests.post(
                url, data=body_str.encode("utf-8"), headers=headers,
                cookies={"x-token": self.admin_token or "", "x-pass-pid": "0", "x-csp-uid": "s0000"},
                timeout=15,
            )
            data = resp.json()
            x_rid = resp.headers.get("x-rid", "N/A")
            if data.get("code") not in (200, 600):
                print(f"  ⚠️ 查询实例信息失败: {json.dumps(data, ensure_ascii=False)} (x-rid: {x_rid})")
                return []

            # 遍历实例列表，找卡住的任务
            stuck = []
            instances = data.get("data", {}).get("all", []) or data.get("data", [])
            if isinstance(instances, dict):
                instances = [instances]
            for inst in instances:
                if not isinstance(inst, dict):
                    continue
                proc_id = inst.get("processId") or inst.get("instanceId") or self.proc_ins_id
                # 不同返回格式兼容：taskList / tasks / children
                tasks = inst.get("taskList") or inst.get("tasks") or inst.get("children") or []
                if isinstance(tasks, dict):
                    tasks = tasks.get("all", []) or tasks.get("records", []) or []
                for task in tasks:
                    if not isinstance(task, dict):
                        continue
                    # 跳过已完成的
                    if task.get("endTime") or task.get("deleteReason"):
                        continue
                    tid = task.get("taskId") or task.get("id")
                    tdk = task.get("taskDefKey") or task.get("taskDefinitionKey") or ""
                    tdn = task.get("taskDefName") or task.get("taskName") or task.get("name") or ""
                    if tid:
                        stuck.append({
                            "processId": proc_id,
                            "taskId": str(tid),
                            "taskDefKey": str(tdk),
                            "taskDefName": str(tdn),
                        })
            return stuck

        except Exception as e:
            print(f"  ⚠️ 查询实例异常: {type(e).__name__}: {e}")
            return []

    def _add_task_user(self, process_id: str, task_id: str,
                       task_def_key: str, task_def_name: str,
                       users: list[dict]) -> bool:
        """
        通过 admin 接口给任务增加办理人。
        POST /mg/workflow-api/task/addTaskUser
        users: [{"userId": ..., "userCode": ..., "userName": ...}]
        """
        if not self.admin_token:
            print(f"  ⚠️ admin_token 为空，尝试重新登录 admin ...")
            fresh = self._admin_refresh_token()
            if fresh:
                self.admin_token = fresh
            if not self.admin_token:
                print(f"  ❌ 无法获取 admin_token，无法增加办理人")
                return False
        endpoint = "/mg/workflow-api/task/addTaskUser"
        url = f"{self.admin_base_url}{endpoint}"
        body = {
            "taskDefKey": task_def_key,
            "processId": process_id,
            "taskId": task_id,
            "taskDefName": task_def_name,
            "users": users,
        }

        ts = int(time.time() * 1000)
        body_str = json.dumps(body, separators=(",", ":"), ensure_ascii=False)
        step1 = hashlib.md5(f"{endpoint}{body_str}{self.sgw_salt}".encode()).hexdigest()
        sign = hashlib.md5(f"{step1}{ts}".encode()).hexdigest()

        headers = {
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json",
            "X-TOKEN": self.admin_token or "",
            "X-SIGN": sign,
            "X-TIMESTAMP": str(ts),
        }
        try:
            resp = raw_requests.post(
                url, data=body_str.encode("utf-8"), headers=headers,
                cookies={"x-token": self.admin_token or "", "x-pass-pid": "0", "x-csp-uid": "s0000"},
                timeout=15,
            )
            data = resp.json()
            x_rid = resp.headers.get("x-rid", "N/A")
            if data.get("code") in (200, 600):
                names = ", ".join(u.get("userName", "?") for u in users)
                print(f"  ✅ 已为任务 [{task_def_name}] 增加办理人: {names} (x-rid: {x_rid})")
                return True
            print(f"  ⚠️ 增加办理人失败: {json.dumps(data, ensure_ascii=False)} (x-rid: {x_rid})")
            return False
        except Exception as e:
            print(f"  ⚠️ 增加办理人异常: {type(e).__name__}: {e}")
            return False
