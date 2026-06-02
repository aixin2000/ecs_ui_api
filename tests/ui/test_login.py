"""
ECS 登录页面 UI 测试
"""
import pytest
import allure


@allure.feature("认证模块 UI")
class TestLoginUI:

    @allure.story("用户登录")
    @allure.title("UI 登录成功")
    def test_login_success(self, page):
        """用有效账号登录，验证跳转到首页"""
        from pages.login_page import LoginPage
        login = LoginPage(page)
        login.open()
        login.login("229876", "229876")
        # 等待登录成功（URL 跳转或出现首页元素）
        success = login.wait_for_login_success(timeout=15000)
        assert success, f"登录后未跳转到首页，当前 URL: {page.url}"

    @allure.story("用户登录")
    @allure.title("UI 登录失败 - 缺少员工号")
    def test_login_missing_employee_no(self, page):
        """只填密码不填员工号，验证「用户名不能为空」"""
        from pages.login_page import LoginPage
        login = LoginPage(page)
        login.open()
        login.enter_password("229876")
        login.click_login()
        err = login.get_error_message(timeout=5000)
        assert err, "未出现错误提示"
        assert "用户名不能为空" in err or "员工号" in err, f"错误提示不明确: {err}"

    @allure.story("用户登录")
    @allure.title("UI 登录失败 - 缺少密码")
    def test_login_missing_password(self, page):
        """填员工号不填密码，验证「密码不能为空」"""
        from pages.login_page import LoginPage
        login = LoginPage(page)
        login.open()
        login.enter_employee_no("229876")
        login.click_login()
        err = login.get_error_message(timeout=5000)
        assert err, "未出现错误提示"
        assert "密码不能为空" in err or "密码" in err, f"错误提示不明确: {err}"
