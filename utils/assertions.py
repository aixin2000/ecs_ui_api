"""
自定义断言工具
提供 API 响应断言、UI 断言等复用方法。
所有断言自动打印日志 & 附加到 Allure 报告。
"""

import json
import logging
from typing import Any, Union, List
import requests
from playwright.sync_api import Page
import allure

logger = logging.getLogger("ui_api_model")


class AssertionError(Exception):
    pass


def _log_assert(desc: str, passed: bool, detail: str = ""):
    """打印断言日志 + Allure attach"""
    tag = "✅" if passed else "❌"
    msg = f"{tag} Assert: {desc}"
    if detail:
        msg += f" | {detail}"
    (logger.info if passed else logger.error)(msg)
    allure.attach(
        msg,
        name=f"Assert: {desc[:40]}",
        attachment_type=allure.attachment_type.TEXT,
    )


def _to_dict(obj: Any) -> dict:
    """统一转为 dict（支持 Response 对象或 dict）"""
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "json"):
        return obj.json()
    raise TypeError(f"不支持的类型: {type(obj)}")


def assert_status_code(
    response: Any,
    expected: Union[int, tuple] = 200,
    message: str = "",
):
    """断言 HTTP 状态码"""
    if hasattr(response, "status_code"):
        actual = response.status_code
    elif isinstance(response, dict):
        actual = response.get("code", 0)
    else:
        raise TypeError(f"不支持的类型: {type(response)}")

    desc = f"status_code == {expected}"
    detail = f"actual={actual}"
    if isinstance(expected, int):
        passed = actual == expected
        err_msg = message or f"期望状态码 {expected}，实际 {actual}"
    else:
        passed = actual in expected
        err_msg = message or f"期望状态码在 {expected} 中，实际 {actual}"
    _log_assert(desc, passed, detail)
    if not passed:
        body = response.text[:500] if hasattr(response, "text") else str(response)[:500]
        raise AssertionError(f"{err_msg}\n响应: {body}")


def assert_json_has_keys(
    response: Any,
    keys: List[str],
    message: str = "",
):
    """断言响应 JSON 包含指定 keys"""
    data = _to_dict(response)
    if isinstance(data, list):
        _log_assert("json_has_keys (list)", False, "响应是列表，无法检查 keys")
        raise AssertionError("响应是列表，无法检查 keys")
    missing = [k for k in keys if k not in data]
    desc = f"JSON 包含 keys: {keys}"
    detail = f"actual keys: {list(data.keys())}"
    passed = len(missing) == 0
    _log_assert(desc, passed, detail)
    if not passed:
        msg = message or f"JSON 缺少 keys: {missing}"
        raise AssertionError(f"{msg}\n可用 keys: {list(data.keys())}")


def assert_json_value(
    response: Any,
    key: str,
    expected: Any,
    data: dict = None,
):
    """断言响应 JSON 中某个字段的值"""
    data = data or _to_dict(response)
    actual = data.get(key)
    desc = f"json['{key}'] == {expected!r}"
    detail = f"actual={actual!r}"
    passed = actual == expected
    _log_assert(desc, passed, detail)
    if not passed:
        raise AssertionError(
            f"字段 '{key}' 期望 {expected!r}，实际 {actual!r}"
        )


def assert_json_field_exists(
    response: Any,
    key: str,
):
    """断言响应 JSON 包含某个 key（不校验值）"""
    data = _to_dict(response)
    if isinstance(data, list):
        _log_assert(f"json has key '{key}'", False, "响应是列表")
        raise AssertionError("响应是列表，无法检查 key")
    exists = key in data
    desc = f"json has key '{key}'"
    detail = f"actual keys: {list(data.keys())}"
    _log_assert(desc, exists, detail)
    if not exists:
        raise AssertionError(
            f"JSON 缺少 key '{key}'，可用 keys: {list(data.keys())}"
        )


def assert_json_type(
    response: Any,
    key: str,
    expected_type: type,
):
    """断言响应 JSON 中某个字段的类型"""
    data = _to_dict(response)
    actual = data.get(key)
    desc = f"json['{key}'] type == {expected_type.__name__}"
    detail = f"actual type={type(actual).__name__}, value={actual!r}"
    passed = isinstance(actual, expected_type)
    _log_assert(desc, passed, detail)
    if not passed:
        raise AssertionError(
            f"字段 '{key}' 期望类型 {expected_type.__name__}，"
            f"实际 {type(actual).__name__}，值: {actual!r}"
        )


def assert_response_time(
    response: requests.Response,
    max_ms: int = 5000,
):
    """断言 API 响应时间在阈值内"""
    elapsed_ms = response.elapsed.total_seconds() * 1000
    desc = f"响应时间 <= {max_ms}ms"
    detail = f"actual={elapsed_ms:.0f}ms"
    passed = elapsed_ms <= max_ms
    _log_assert(desc, passed, detail)
    if not passed:
        raise AssertionError(
            f"响应时间 {elapsed_ms:.0f}ms 超过阈值 {max_ms}ms"
        )


def assert_list_not_empty(response: Any):
    """断言响应 JSON 是非空列表"""
    data = _to_dict(response)
    is_list = isinstance(data, list)
    not_empty = is_list and len(data) > 0
    desc = "响应是非空列表"
    detail = f"type={type(data).__name__}, len={len(data) if is_list else 'N/A'}"
    passed = not_empty
    _log_assert(desc, passed, detail)
    if not passed:
        raise AssertionError(
            f"期望非空列表，实际 type={type(data).__name__}, data={str(data)[:200]}"
        )


def assert_page_loaded(page: Page, url_pattern: str = None):
    """断言页面已加载"""
    actual_url = page.url
    desc = f"页面已加载, URL 包含 '{url_pattern}'" if url_pattern else "页面已加载"
    detail = f"actual_url={actual_url}"
    if url_pattern:
        passed = url_pattern in actual_url
    else:
        passed = bool(actual_url)
    _log_assert(desc, passed, detail)
    if not passed:
        raise AssertionError(
            f"URL 不匹配: 期望包含 '{url_pattern}'，实际 '{actual_url}'"
        )


def assert_element_count(page: Page, selector: str, min_count: int = 1):
    """断言页面元素数量 >= min_count"""
    count = page.locator(selector).count()
    desc = f"元素 '{selector}' 数量 >= {min_count}"
    detail = f"actual_count={count}"
    passed = count >= min_count
    _log_assert(desc, passed, detail)
    if not passed:
        raise AssertionError(
            f"元素 '{selector}' 数量 {count} < 期望最小值 {min_count}"
        )


def assert_true(condition: bool, desc: str, detail: str = ""):
    """通用布尔断言"""
    _log_assert(desc, condition, detail)
    if not condition:
        raise AssertionError(f"断言失败: {desc} | {detail}")
