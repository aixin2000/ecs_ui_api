"""
ECS 差旅申请单暂存 API 测试
"""
import pytest
import allure


@allure.feature("差旅申请")
class TestDraftTravelApply:

    @allure.story("暂存草稿")
    @allure.title("暂存差旅申请单 — 正例")
    def test_save_draft_travel_apply_success(self, auth, ecs_cost):
        """登录后暂存一张差旅申请单草稿，验证返回成功"""
        # 1. 登录
        login_resp = auth.login("229876", "229876")
        assert login_resp["code"] in (200, 600), f"登录失败: {login_resp}"

        user_id = login_resp.get("data", {}).get("id", 10010000000187)

        # 2. 构造差旅申请单数据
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
            "days": 1,
            "leaveCityId": 4,
            "leaveCityName": "重庆",
            "leaveAreaType": "CITY",
            "arriveCityId": 110,
            "arriveCityName": "延安",
            "areaType": "CITY",
            "standardType": "FJ",
            "ifCtrip": True,
            "wayType": "ONE_WAY",
            "kilometers": 0,
            "amount": {"amount": 0},
            "tableId": "row_20",
        }]

        # 3. 暂存草稿
        resp = ecs_cost.save_draft_travel_apply(
            apply_user=apply_user,
            pay_company=pay_company,
            reason="测试自动化差旅申请单",
            travel_user_no="229876",
            travel_user_name="艾鑫",
            traffic=traffic,
        )

        # 4. 验证
        code = resp.get("code")
        assert code in (200, 0), f"暂存失败，code={code}, resp={resp}"

        data = resp.get("data")
        allure.attach(
            str(resp),
            name="Draft Response",
            attachment_type=allure.attachment_type.JSON,
        )

        # 暂存成功：data 可能为 true 或包含 billNo 的对象
        msg = resp.get("msg", "")
        assert code == 200, f"暂存失败: code={code}, msg={msg}"

        if isinstance(data, dict):
            bill_no = data.get("billNo") or data.get("id")
            assert bill_no, f"暂存成功但未返回草稿单号: {resp}"
