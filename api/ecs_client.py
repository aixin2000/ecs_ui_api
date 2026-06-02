"""
ECS 费控业务 API 客户端
封装费用申请/报销/草稿等业务接口。
继承 BaseAPI，复用 Session 和 SGW 签名。
"""

import time
from datetime import datetime, timedelta
import allure
from typing import Optional
from api.base_api import BaseAPI


class ECSCostClient(BaseAPI):
    """ECS 费控平台业务客户端"""

    # ── 工具 ──

    @staticmethod
    def get_dynamic_travel_dates(days: int = 1, offset_days: int = 0) -> dict:
        """
        动态生成差旅起止时间（毫秒级时间戳），避免与已有申请冲突。

        Args:
            days: 行程天数，默认 1 天
            offset_days: 偏移天数，0=从今天开始

        Returns:
            {"start_ms": ..., "end_ms": ..., "start_ts": ..., "end_ts": ...}
        """
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        start_day = today + timedelta(days=offset_days)
        end_day = start_day + timedelta(days=days)
        return {
            "start_ms": int(start_day.timestamp() * 1000),
            "end_ms": int((end_day + timedelta(days=1) - timedelta(milliseconds=1)).timestamp() * 1000),
            "start_ts": int(start_day.timestamp()),
            "end_ts": int((end_day + timedelta(days=1)).timestamp()),
        }

    # ── 草稿相关 ──

    def save_draft_travel_apply(
        self,
        *,
        apply_user: dict,
        pay_company: dict,
        reason: str,
        travel_user_no: str,
        travel_user_name: str,
        travel_user_level: str = "7",
        budget_org_code: str = "23006",
        budget_org_name: str = "数字化中心-研发部",
        traffic: list = None,
        start_date_ms: int = None,
        end_date_ms: int = None,
        fee_type_code: str = "FL001",
        fee_type_name: str = "日常差旅",
    ) -> dict:
        """
        暂存差旅申请单草稿

        PUT /mg/ecs-api/draftOrder/saveOrUpdate

        Args:
            apply_user: 申请人信息 dict，需包含 id/no/name/finalLevelDeptCode 等字段
            pay_company: 支付公司信息 dict，需包含 companyCode/companyName
            reason: 申请事由
            travel_user_no: 出差人工号
            travel_user_name: 出差人姓名
            travel_user_level: 出差人级别
            budget_org_code: 预算组织编码
            budget_org_name: 预算组织名称
            traffic: 交通行程列表
            start_date_ms: 开始日期（毫秒时间戳）
            end_date_ms: 结束日期（毫秒时间戳）
            fee_type_code: 费用类型编码
            fee_type_name: 费用类型名称

        Returns:
            API 响应 JSON dict
        """
        now_ms = int(time.time() * 1000)
        start = start_date_ms or now_ms
        end = end_date_ms or (now_ms + 86400000)  # 默认 +1 天

        body = {
            "auditComment": "",
            "workflowInstanceId": None,
            "applyUser": apply_user,
            "reimburseTypeCode": "CCSQ",
            "reimburseTypeName": "差旅申请单",
            "applyTime": now_ms,
            "billNo": None,
            "feeTypeCode": fee_type_code,
            "feeTypeName": fee_type_name,
            "payCompany": {
                "companyCode": pay_company.get("companyCode", ""),
                "companyName": pay_company.get("companyName", ""),
                "bankAccount": pay_company.get("bankAccount"),
                "bankName": pay_company.get("bankName"),
            },
            "travelUserNo": travel_user_no,
            "travelUserName": travel_user_name,
            "travelUserLevel": travel_user_level,
            "budgetOrganizationCode": budget_org_code,
            "budgetOrganizationName": budget_org_name,
            "exhibitionType": None,
            "retinueUserNo": None,
            "retinueUserName": None,
            "retinueUserLevel": None,
            "beginAndEndTime": [start, end],
            "startDate": start,
            "endDate": end,
            "amount": {
                "currencyCode": "RMB",
                "currencyName": "人民币",
                "exchangeRate": 1,
            },
            "reason": reason,
            "traffics": traffic or [],
            "accommodations": [],
            "subsidies": [],
            "otherExpenses": [],
            "attachmentList": [],
            "status": None,
            "ecsBudgetOrderItemVO": {
                "budgetAmount": 0,
                "occupyAmount": 0,
                "deductionsAmount": 0,
                "availableBudgetAmount": 0,
            },
            "isSubmit": False,
        }

        with allure.step("暂存差旅申请单"):
            resp = self.put(
                "/mg/ecs-api/draftOrder/saveOrUpdate",
                json=body,
            )
            return resp.json()

    def query_drafts(self, reimburse_type_code: str = None, proc_def_key: str = "") -> dict:
        """
        查询当前用户的草稿列表

        POST /mg/ecs-api/draftOrder/queryByCurrentUser
        """
        body = {
            "reimburseTypeCode": reimburse_type_code,
            "procDefKey": proc_def_key,
        }
        with allure.step("查询草稿列表"):
            resp = self.post(
                "/mg/ecs-api/draftOrder/queryByCurrentUser",
                json=body,
            )
            return resp.json()

    def query_flow_info(self, user_id: int, tenant: str = "FIN_ECS") -> dict:
        """
        查询当前用户流程信息

        POST /mg/workflow-api/extUdInstanceOrderForm/queryCurrentUserFlowInfo
        """
        body = {"userId": user_id, "tenant": tenant}
        with allure.step("查询流程信息"):
            resp = self.post(
                "/mg/workflow-api/extUdInstanceOrderForm/queryCurrentUserFlowInfo",
                json=body,
            )
            return resp.json()

    # ── 提交差旅申请 ──

    def submit_travel_apply(
        self,
        *,
        draft_order_id: int,
        apply_user: dict,
        pay_company: dict,
        reason: str,
        travel_user_no: str,
        travel_user_name: str,
        travel_user_level: str = "7",
        budget_org_code: str = "23006",
        budget_org_name: str = "数字化中心-研发部",
        traffic: list = None,
        accommodations: list = None,
        subsidies: list = None,
        other_expenses: list = None,
        start_date_ms: int = None,
        end_date_ms: int = None,
        fee_type_code: str = "FL001",
        fee_type_name: str = "日常差旅",
    ) -> dict:
        """
        提交差旅申请单（从草稿提交）

        PUT /mg/ecs-api/travelApplyOrder/saveOrUpdate

        Args:
            draft_order_id: 草稿单 ID（从 query_drafts 获取）
            apply_user: 申请人信息
            pay_company: 支付公司信息
            reason: 申请事由
            travel_user_no: 出差人工号
            travel_user_name: 出差人姓名
            travel_user_level: 出差人级别
            budget_org_code: 预算组织编码
            budget_org_name: 预算组织名称
            traffic: 交通行程列表
            accommodations: 住宿列表
            subsidies: 补贴列表
            other_expenses: 其他费用列表
            start_date_ms: 开始日期（毫秒时间戳），默认今天
            end_date_ms: 结束日期（毫秒时间戳），默认明天
            fee_type_code: 费用类型编码
            fee_type_name: 费用类型名称

        Returns:
            API 响应 JSON dict
        """
        dates = self.get_dynamic_travel_dates(days=0)
        now_ms = int(time.time() * 1000)
        start = start_date_ms or dates["start_ms"]
        end = end_date_ms or dates["end_ms"]

        body = {
            "exhibitionType": None,
            "reason": reason,
            "ecsBudgetOrderItemVO": {
                "availableBudgetAmount": 0,
                "budgetAmount": 0,
                "deductionsAmount": 0,
                "occupyAmount": 0,
            },
            "retinueUserNo": None,
            "accommodations": accommodations or [],
            "draftPageMobileUrl": None,
            "endDate": end,
            "draftOrderId": draft_order_id,
            "reimburseTypeName": "差旅申请单",
            "travelUserName": travel_user_name,
            "retinueUserName": None,
            "draftPageUrl": f"/businessTrip/apply/edit/draft/{draft_order_id}",
            "applyUser": apply_user,
            "reimburseTypeCode": "CCSQ",
            "attachmentList": [],
            "travelUserNo": travel_user_no,
            "applyTime": now_ms,
            "billNo": None,
            "workflowInstanceId": None,
            "budgetOrganizationName": budget_org_name,
            "amount": {
                "currencyName": "人民币",
                "exchangeRate": 1,
                "currencyCode": "RMB",
            },
            "otherExpenses": other_expenses or [],
            "payCompany": {
                "bankAccount": pay_company.get("bankAccount"),
                "companyCode": pay_company.get("companyCode", ""),
                "companyName": pay_company.get("companyName", ""),
                "bankName": pay_company.get("bankName"),
            },
            "isSubmit": True,
            "feeTypeName": fee_type_name,
            "retinueUserLevel": None,
            "traffics": traffic or [],
            "travelUserLevel": travel_user_level,
            "feeTypeCode": fee_type_code,
            "subsidies": subsidies or [],
            "auditComment": "",
            "budgetOrganizationCode": budget_org_code,
            "beginAndEndTime": [start, end],
            "startDate": start,
            "status": None,
        }

        with allure.step("提交差旅申请单"):
            resp = self.put(
                "/mg/ecs-api/travelApplyOrder/saveOrUpdate",
                json=body,
            )
            return resp.json()
