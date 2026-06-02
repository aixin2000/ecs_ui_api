"""
登录接口业务测试
"""
import pytest
import allure
from utils.assertions import (
    assert_json_value,
    assert_json_field_exists,
    assert_status_code,
)


@allure.feature("认证模块")
class TestLogin:

    @allure.story("用户登录")
    @allure.title("登录成功 - 返回 token")
    def test_login_success(self, auth):
        """用有效账号登录，验证返回 code=200 且包含 token"""
        with allure.step("发送登录请求"):
            resp_data = auth.login(employee_no="229876", password="229876")

        with allure.step("验证响应 code=200"):
            assert_json_value(resp_data, "code", 200)

        with allure.step("验证 data 包含 token"):
            from utils.assertions import assert_true
            assert_json_field_exists(resp_data, "data")
            token = resp_data["data"].get("token")
            assert_true(bool(token), "token 非空", f"token={str(token)[:20]}...")

    @allure.story("用户登录")
    @allure.title("登录失败 - 缺少员工号")
    def test_login_missing_employee_no(self, auth):
        """请求体缺少 employeeNo，验证返回参数校验错误"""
        resp = auth.post("/mg/drp-user-api/userAccount/login", json={
            "password": "229876",
            "callbackType": "ECS",
            "belongType": "ECS_LOGIN_USERS",
        }).json()

        with allure.step("验证返回 code=400"):
            assert_json_value(resp, "code", 400)

        with allure.step("验证错误信息包含校验提示"):
            msg = resp.get("msg", "")
            allure.attach(f"msg={msg}", name="Error Msg")
            assert "must not be blank" in msg, f"期望校验错误: {resp}"

    @allure.story("用户登录")
    @allure.title("登录失败 - 缺少密码")
    def test_login_missing_password(self, auth):
        """请求体缺少 password，验证返回参数校验错误"""
        resp = auth.post("/mg/drp-user-api/userAccount/login", json={
            "employeeNo": "229876",
            "callbackType": "ECS",
            "belongType": "ECS_LOGIN_USERS",
        }).json()

        with allure.step("验证返回 code=400"):
            assert_json_value(resp, "code", 400)

        with allure.step("验证错误信息包含校验提示"):
            msg = resp.get("msg", "")
            allure.attach(f"msg={msg}", name="Error Msg")
            assert "must not be blank" in msg, f"期望校验错误: {resp}"
