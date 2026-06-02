"""
多环境配置管理
通过 ENV 环境变量切换：ENV=uat pytest  或  ENV=qa pytest
默认 UAT 环境
"""

import os
from dataclasses import dataclass, field
from typing import Dict


@dataclass
class EnvConfig:
    """单个环境的配置"""
    base_url: str
    api_base: str
    timeout: int = 30
    browser_headless: bool = True
    browser_slow_mo: int = 0  # 毫秒, 调试时减慢操作速度


# ── 环境定义 ──────────────────────────────────────────

ENVS: Dict[str, EnvConfig] = {
    "uat": EnvConfig(
        base_url="https://uat-ecs.mg-pen.com/#/",
        api_base="https://uat-ecs.mg-pen.com",
        timeout=30,
        browser_headless=True,
    ),
    "qa": EnvConfig(
        base_url="https://qa-ecs.mg-pen.com/#/",
        api_base="https://qa-ecs.mg-pen.com",
        timeout=30,
        browser_headless=True,
    ),
}


class Config:
    """全局配置入口"""

    ENV: str = os.getenv("ENV", "uat")

    @classmethod
    def get(cls) -> EnvConfig:
        """获取当前环境配置"""
        env = ENVS.get(cls.ENV)
        if env is None:
            raise ValueError(
                f"未知环境: {cls.ENV}，可用环境: {list(ENVS.keys())}"
            )
        return env

    @classmethod
    def get_base_url(cls) -> str:
        return cls.get().base_url

    @classmethod
    def get_api_base(cls) -> str:
        return cls.get().api_base

    @classmethod
    def get_timeout(cls) -> int:
        return cls.get().timeout

    # ── 页面路由 ──────────────────────────────────────

    ROUTES = {
        "home": "/index",
        "pre_approval": "/preApproval",
        "expense_reimburse": "/expenseReimburse",
        "loan_repay": "/loanRepay",
        "promotion": "/promotion",
        "self_service": "/selfService",
        "report": "/report",
        "rule_config": "/ruleConfig",
    }

    @classmethod
    def route(cls, page_name: str) -> str:
        """获取页面完整 URL"""
        path = cls.ROUTES.get(page_name)
        if path is None:
            raise ValueError(
                f"未知页面: {page_name}，已知: {list(cls.ROUTES.keys())}"
            )
        return f"{cls.get_base_url()}{path}"

    # ── SGW 网关签名 ──────────────────────────────────

    SGW_SALT: str = "ehdQILITTEK1PXs3PVVngkAE04haa1137g4HHSFgVaRQgU8kyZg9ew88WcAR93uM"
    SGW_SIGN_HEADER: str = "X-SIGN"
    SGW_TIMESTAMP_HEADER: str = "X-TIMESTAMP"

    # ── API 端点 ──────────────────────────────────────

    API_ENDPOINTS = {
        "auth": {
            "login": "/mg/drp-user-api/userAccount/login",
            "logout": "/mg/drp-user-api/userAccount/logout",
            "user_info": "/mg/drp-user-api/userAccount/getUserInfo",
            "change_password": "/mg/drp-user-api/userAccount/changePassWord",
        },
        "user": {
            "detail": "/mg/drp-user-api/employee/detail",
            "batch": "/mg/drp-user-api/employee/batchEmployee",
        },
        "workflow": {
            "todo_list": "/mg/workflow-api/task/myTodoPageList",
            "done_list": "/mg/workflow-api/task/myFinishedPageList",
            "apply_list": "/mg/workflow-api/task/myApplyPageList",
        },
        "expense": {
            "travel_apply_detail": "/mg/ecs-api/travelApplyOrder/detail",
            "travel_apply_save": "/mg/ecs-api/travelApplyOrder/saveOrUpdate",
            "travel_reimburse_detail": "/mg/ecs-api/travelReimburseOrder/detail",
            "draft_save": "/mg/ecs-api/draftOrder/saveOrUpdate",
            "draft_list": "/mg/ecs-api/draftOrder/queryByCurrentUser",
        },
        "dict": {
            "item": "/mg/ecs-api/dict/item",
        },
        "budget": {
            "query": "/mg/ecs-api/budget/query",
        },
    }

    @classmethod
    def api_endpoint(cls, module: str, action: str) -> str:
        """获取 API 端点路径"""
        endpoints = cls.API_ENDPOINTS.get(module)
        if endpoints is None:
            raise ValueError(
                f"未知 API 模块: {module}，已知: {list(cls.API_ENDPOINTS.keys())}"
            )
        path = endpoints.get(action)
        if path is None:
            raise ValueError(
                f"未知操作: {module}.{action}，已知: {list(endpoints.keys())}"
            )
        return path
