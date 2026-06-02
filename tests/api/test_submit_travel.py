"""
ECS 提交差旅申请单 API 测试
"""
import random
import pytest
import allure
from datetime import datetime, timedelta


@allure.feature("差旅申请")
class TestSubmitTravelApply:

    # ── 正例 ──

    @allure.story("提交申请")
    @allure.title("提交差旅申请单 — 正例（动态1天日期）")
    def test_submit_travel_apply_success(self, auth, ecs_cost):
        """
        完整流程：登录 → 暂存草稿 → 获取 draftOrderId → 提交申请
        起止时间动态生成（仅1天），避免与已有申请冲突
        """
        # 1. 登录
        login_resp = auth.login("229876", "229876")
        assert login_resp["code"] in (200, 600), f"登录失败: {login_resp}"

        user_id = login_resp.get("data", {}).get("id", 10010000000187)

        # 2. 动态生成起止时间（同一天，随机远距离偏移避免冲突）
        dates = ecs_cost.get_dynamic_travel_dates(days=0, offset_days=random.randint(500, 1500))

        # 3. 基础参数
        apply_user = {
            "id": user_id,
            "no": "229876",
            "name": "艾鑫",
            "finalLevelDeptCode": "00321",
            "finalLevelDeptName": "测试组",
            "deptLinkCode": "00019:00138:00321",
            "deptLinkName": "数字化中心:研发部:测试组",
        }
        pay_company = {
            "companyCode": "1",
            "companyName": "上海晨光文具股份有限公司",
        }
        traffic = [{
            "standard": None,
            "amount": {"amount": 0},
            "ifCtrip": True,
            "leaveCityId": 4,
            "arriveCityName": "延安",
            "wayType": "ONE_WAY",
            "leaveCityName": "重庆",
            "areaType": "CITY",
            "kilometers": 0,
            "leaveAreaType": "CITY",
            "days": 1,
            "standardType": "FJ",
            "arriveCityId": 110,
            "beginAndEndTime": [None, None],
            "tableId": "row_test1",
        }]

        # 4. 暂存草稿
        draft_resp = ecs_cost.save_draft_travel_apply(
            apply_user=apply_user,
            pay_company=pay_company,
            reason="测试自动化-提交差旅申请",
            travel_user_no="229876",
            travel_user_name="艾鑫",
            traffic=traffic,
            start_date_ms=dates["start_ms"],
            end_date_ms=dates["end_ms"],
        )
        assert draft_resp.get("code") == 200, f"暂存草稿失败: {draft_resp}"

        # 5. 查草稿列表获取 draftOrderId
        drafts = ecs_cost.query_drafts()
        draft_list = drafts.get("data", {}).get("all", [])
        assert len(draft_list) > 0, "草稿列表为空"
        draft_order_id = draft_list[0].get("draftOrderId")
        assert draft_order_id, f"未获取到 draftOrderId: {draft_list[0]}"

        allure.attach(
            f"draftOrderId={draft_order_id}\ndates: {dates['start_ms']} → {dates['end_ms']}",
            name="Submit Context",
            attachment_type=allure.attachment_type.TEXT,
        )

        # 6. 提交申请
        submit_resp = ecs_cost.submit_travel_apply(
            draft_order_id=draft_order_id,
            apply_user=apply_user,
            pay_company=pay_company,
            reason="测试自动化-提交差旅申请",
            travel_user_no="229876",
            travel_user_name="艾鑫",
            traffic=traffic,
            start_date_ms=dates["start_ms"],
            end_date_ms=dates["end_ms"],
        )

        allure.attach(
            str(submit_resp),
            name="Submit Response",
            attachment_type=allure.attachment_type.JSON,
        )

        # 7. 验证
        code = submit_resp.get("code")
        msg = submit_resp.get("msg", "")
        assert code == 200, f"提交失败: code={code}, msg={msg}"

