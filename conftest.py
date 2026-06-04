"""
Pytest 全局配置 & Fixtures
提供 browser、page、api_client、auth_client、log、test_data 等 fixture
"""

import os
import time
import pytest
import allure
from playwright.sync_api import sync_playwright

from config.config import Config
from api.base_api import BaseAPI
from api.auth import ECSAuth
from utils.logger import get_logger


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Pytest 配置
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def pytest_configure(config):
    """pytest 启动配置"""
    config.addinivalue_line("markers", "smoke: 冒烟测试")
    config.addinivalue_line("markers", "api: API 测试")
    config.addinivalue_line("markers", "ui: UI 测试")
    config.addinivalue_line("markers", "integration: 集成测试")
    config.addinivalue_line("markers", "regression: 回归测试")
    config.addinivalue_line("markers", "slow: 慢速测试")


def pytest_collection_modifyitems(config, items):
    """自动给测试文件添加 marker"""
    for item in items:
        file_path = str(item.fspath)
        if "/api/" in file_path:
            item.add_marker(pytest.mark.api)
        elif "/ui/" in file_path:
            item.add_marker(pytest.mark.ui)
        elif "/integration/" in file_path:
            item.add_marker(pytest.mark.integration)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 日志 Fixture
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@pytest.fixture(scope="session")
def log():
    """全 session 共享的日志记录器"""
    return get_logger()


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 环境信息
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@pytest.fixture(scope="session", autouse=True)
def env_info(log):
    """自动记录当前运行环境"""
    env = Config.get()
    log.info(f"运行环境: ENV={Config.ENV}")
    log.info(f"Base URL: {env.base_url}")
    log.info(f"API Base: {env.api_base}")

    allure.attach(
        f"ENV: {Config.ENV}\nBase URL: {env.base_url}\nAPI Base: {env.api_base}",
        name="Environment",
        attachment_type=allure.attachment_type.TEXT,
    )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Browser Fixtures（UI 测试）
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@pytest.fixture(scope="session")
def browser():
    """Session 级别的浏览器实例"""
    env_conf = Config.get()
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=env_conf.browser_headless,
            slow_mo=env_conf.browser_slow_mo,
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        yield browser
        browser.close()


@pytest.fixture(scope="function")
def page(browser, request):
    """
    函数级别的独立 Page（每个用例一个 clean context）
    失败时自动截图
    """
    context = browser.new_context(
        viewport={"width": 1440, "height": 900},
        locale="zh-CN",
    )
    page = context.new_page()
    page.set_default_timeout(Config.get().timeout * 1000)

    yield page

    # ── 失败截图 ──
    if hasattr(request.node, "rep_call") and request.node.rep_call.failed:
        os.makedirs("screenshots", exist_ok=True)
        timestamp = int(time.time() * 1000)
        name = request.node.name.replace("/", "_").replace("[", "_").replace("]", "")
        screenshot_path = os.path.join(
            "screenshots", f"FAIL_{name}_{timestamp}.png"
        )
        try:
            page.screenshot(path=screenshot_path, full_page=True)
            allure.attach.file(
                screenshot_path,
                name="Failure Screenshot",
                attachment_type=allure.attachment_type.PNG,
            )
        except Exception:
            pass

    context.close()


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# API Fixture
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@pytest.fixture(scope="session")
def api_client():
    """
    Session 级别的 API 客户端（带 SGW 签名）
    """
    env = Config.get()
    client = BaseAPI(
        base_url=env.api_base,
        timeout=env.timeout,
        sgw_salt=Config.SGW_SALT,
    )
    yield client
    client.close()


@pytest.fixture(scope="session")
def auth_client(api_client):
    """
    Session 级别的认证客户端（继承 api_client 的 session）
    """
    auth = ECSAuth(
        base_url=Config.get().api_base,
        sgw_salt=Config.SGW_SALT,
    )
    # 共享 session，登录后 cookie 对所有客户端生效
    auth.session = api_client.session
    yield auth
    auth.session = None  # 不重复关闭 session


@pytest.fixture(scope="function")
def api(api_client, log):
    """
    函数级别的 API 客户端别名
    每个用例名自动注入日志上下文
    """
    return api_client


@pytest.fixture(scope="function")
def auth(auth_client, log):
    """函数级别的认证客户端别名"""
    return auth_client


@pytest.fixture(scope="function")
def ecs_cost(auth_client):
    """
    函数级别的 ECS 费控业务客户端
    与 auth_client 共享 session（含登录 Cookie）
    """
    from api.ecs_client import ECSCostClient

    client = ECSCostClient(
        base_url=Config.get().api_base,
        sgw_salt=Config.SGW_SALT,
    )
    client.session = auth_client.session  # 复用已登录 session
    return client


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# DB Fixture
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@pytest.fixture(scope="function")
def db():
    """
    DB 查询助手 fixture
    用于查询审批人工号、流程实例 ID 等
    """
    from utils.db_helper import DBHelper
    return DBHelper()


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Test Data Fixture
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@pytest.fixture
def test_data():
    """
    测试数据夹具
    使用方式: test_data.load('test_users.json')
    """
    from utils.data_loader import load_data as _load, get_data_path as _path

    class DataHelper:
        @staticmethod
        def load(filename: str):
            return _load(filename)

        @staticmethod
        def path(filename: str):
            return _path(filename)

        @staticmethod
        def exists(filename: str):
            from utils.data_loader import data_file_exists
            return data_file_exists(filename)

    return DataHelper()


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Pytest Hooks
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """将测试报告附加到 item，供 fixture 读取"""
    outcome = yield
    rep = outcome.get_result()
    setattr(item, "rep_" + rep.when, rep)
