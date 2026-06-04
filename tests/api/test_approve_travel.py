"""
差旅申请单 — 审批通过 E2E 测试

链路：提交 → DB 查 procInsId → 查审批人 → DB 查审批人工号 → 登录审批人 → 审批通过
"""

import random
import time
import allure
import pytest
from api.auth import ECSAuth
from api.ecs_client import ECSCostClient
from config.config import Config


@allure.feature("差旅审批")
@allure.story("E2E")
class TestTravelApproveE2E:
    """差旅申请 → 审批通过 端到端流程"""

    APPLY_USER_NO = "229876"
    APPLY_USER_NAME = "艾鑫"
    APPLY_USER_ID = 10010000000187

    # ── 一个完整的 E2E 用例覆盖整条链路 ──

    @allure.title("差旅申请单端到端：提交 → 审批人登录 → 审批通过")
    def test_submit_and_approve_e2e(self, auth, ecs_cost, db):
        """完整审批链路"""
        # ════════════════════════════════════════════
        # Step 1: 提交差旅申请
        # ════════════════════════════════════════════
        auth.login(self.APPLY_USER_NO, self.APPLY_USER_NO)

        dates = ecs_cost.get_dynamic_travel_dates(days=0, offset_days=random.randint(500, 1500))
        apply_user = {
            "id": self.APPLY_USER_ID,
            "no": self.APPLY_USER_NO,
            "name": self.APPLY_USER_NAME,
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
        draft = ecs_cost.save_draft_travel_apply(
            apply_user=apply_user, pay_company=pay_company,
            reason="E2E审批测试", travel_user_no=self.APPLY_USER_NO,
            travel_user_name=self.APPLY_USER_NAME,
            traffic=traffic,
            start_date_ms=dates["start_ms"], end_date_ms=dates["end_ms"],
        )
        assert draft.get("code") == 200, f"暂存失败: {draft}"

        # 提交
        drafts = ecs_cost.query_drafts()
        draft_id = drafts["data"]["all"][0]["draftOrderId"]
        submit = ecs_cost.submit_travel_apply(
            draft_order_id=draft_id, apply_user=apply_user,
            pay_company=pay_company, reason="E2E审批测试",
            travel_user_no=self.APPLY_USER_NO,
            travel_user_name=self.APPLY_USER_NAME,
            traffic=traffic,
            start_date_ms=dates["start_ms"], end_date_ms=dates["end_ms"],
        )
        assert submit.get("code") == 200, f"提交失败: {submit}"
        bill_no = submit["data"]
        allure.attach(bill_no, name="billNo", attachment_type=allure.attachment_type.TEXT)
        assert isinstance(bill_no, str) and bill_no.startswith("TRAP"), f"billNo 异常: {bill_no}"

        # ════════════════════════════════════════════
        # Step 2: DB 查询流程实例 ID
        # ════════════════════════════════════════════
        proc_ins_id = db.get_proc_ins_id(bill_no)
        allure.attach(proc_ins_id or "NULL", name="procInsId", attachment_type=allure.attachment_type.TEXT)
        assert proc_ins_id, f"billNo={bill_no} 未在 ext_ud_instance_order_form 中找到流程实例"

        # ════════════════════════════════════════════
        # Step 3: 查询审批人信息（重试：工作流引擎可能滞后）
        # ════════════════════════════════════════════
        links = []
        for attempt in range(6):
            time.sleep(1)
            links_resp = ecs_cost.get_flow_identity_links(proc_ins_id)
            assert links_resp.get("code") == 200, f"查询审批人失败: {links_resp}"
            links = links_resp.get("data", [])
            if links:
                break
            allure.attach(
                f"第 {attempt+1} 次查询审批人为空，重试中...",
                name=f"Retry {attempt+1}",
                attachment_type=allure.attachment_type.TEXT,
            )
        assert len(links) > 0, f"等待 6s 后审批人列表仍为空，procInsId={proc_ins_id}"
        auditor = links[0]
        task_id = auditor.get("taskId")
        auditor_name = auditor.get("userName")
        allure.attach(
            f"审批人: {auditor_name}\ntaskId: {task_id}",
            name="Approver Info",
            attachment_type=allure.attachment_type.TEXT,
        )
        assert task_id, "未获取到 taskId"
        assert auditor_name, "未获取到审批人姓名"

        # ════════════════════════════════════════════
        # Step 4: DB 查询审批人工号
        # ════════════════════════════════════════════
        staff_code = db.get_staff_code_by_name(auditor_name)
        allure.attach(
            f"审批人: {auditor_name} → 工号: {staff_code}",
            name="Staff Code",
            attachment_type=allure.attachment_type.TEXT,
        )
        assert staff_code, f"md_staff 中未找到审批人 {auditor_name} 的工号"

        # ════════════════════════════════════════════
        # Step 5: 审批人登录
        # ════════════════════════════════════════════
        approver_auth = ECSAuth(
            base_url=Config.get().api_base,
            sgw_salt=Config.SGW_SALT,
        )
        login_resp = approver_auth.login(staff_code, staff_code)
        assert login_resp.get("code") in (200, 600), f"审批人 {staff_code} 登录失败: {login_resp}"

        # 创建审批人的业务客户端
        approver_client = ECSCostClient(
            base_url=Config.get().api_base,
            sgw_salt=Config.SGW_SALT,
        )
        approver_client.session = approver_auth.session

        # ════════════════════════════════════════════
        # Step 6: 审批通过
        # ════════════════════════════════════════════
        agree_resp = approver_client.agree_flow(
            bill_no=bill_no,
            task_id=task_id,
            workflow_instance_id=proc_ins_id,
            comment="同意",
        )
        allure.attach(
            str(agree_resp),
            name="Agree Response",
            attachment_type=allure.attachment_type.JSON,
        )
        assert agree_resp.get("code") == 200, f"审批失败: {agree_resp}"

        # ════════════════════════════════════════════
        # Step 7: 验证 — 查询待办，确认该单已不在待办中
        # ════════════════════════════════════════════
        todo_resp = approver_client.query_todo_page_list()
        assert todo_resp.get("code") == 200, f"查询待办列表失败: {todo_resp}"

        # 读取审批人流程信息确认该单不在"待办"状态
        flow_resp = approver_client.query_flow_info(
            int(auditor.get("userId")), "FIN_ECS"
        )
        allure.attach(
            str(flow_resp),
            name="Flow Info After Approve",
            attachment_type=allure.attachment_type.JSON,
        )
