"""
ECS 登录页面对象
"""
import allure
from pages.base_page import BasePage


class LoginPage(BasePage):
    """ECS 费控平台登录页"""

    # ── 元素定位 ──
    # 用户名/工号输入框：placeholder="请输入用户名"
    EMPLOYEE_NO_INPUT = "input[placeholder='请输入用户名']"
    # 密码输入框：placeholder="请输入密码"
    PASSWORD_INPUT = "input[placeholder='请输入密码']"
    # 登录按钮：文字为"登录"
    LOGIN_BUTTON = "button:has-text('登录')"
    # 错误提示 — Element UI form validation error messages
    ERROR_MSG = ".el-form-item__error, .el-message--error, .el-message__content, [class*='error']"

    # 首屏元素（登录后）
    HOME_INDICATOR = "[class*='home'], [class*='index'], .el-menu, .sidebar, .aside"

    def __init__(self, page):
        super().__init__(page)

    def open(self, url: str = None):
        """打开登录页，等待 Vue 渲染完成"""
        target = url or "https://uat-ecs.mg-pen.com/#/login"
        with allure.step("打开登录页"):
            self.page.goto(target, wait_until="networkidle")
            # SPA 渲染缓冲
            self.page.wait_for_timeout(2000)
            # 显式等待用户名输入框出现
            self.wait_for_element(self.EMPLOYEE_NO_INPUT, timeout=20_000)

    def enter_employee_no(self, employee_no: str):
        """输入员工号"""
        with allure.step(f"输入员工号: {employee_no}"):
            self.fill(self.EMPLOYEE_NO_INPUT, employee_no)

    def enter_password(self, password: str):
        """输入密码"""
        with allure.step("输入密码"):
            self.fill(self.PASSWORD_INPUT, password)

    def click_login(self):
        """点击登录按钮，然后等待表单验证完成"""
        with allure.step("点击登录"):
            self.click(self.LOGIN_BUTTON)
            # 等待 Element UI 表单验证触发（约 300ms）
            self.page.wait_for_timeout(500)

    def login(self, employee_no: str, password: str):
        """完整登录流程"""
        self.enter_employee_no(employee_no)
        self.enter_password(password)
        self.click_login()

    def get_error_message(self, timeout: int = 3000) -> str:
        """获取页面上所有错误提示文本（等待超时）"""
        try:
            # 等待至少一个错误元素出现
            loc = self.page.locator(self.ERROR_MSG)
            loc.first.wait_for(state="visible", timeout=timeout)
            # 收集所有可见错误文本
            texts = [el.inner_text().strip() for el in loc.all()
                     if el.is_visible() and el.inner_text().strip()]
            return "; ".join(texts) if texts else ""
        except Exception:
            return ""

    def is_login_page(self) -> bool:
        """判断当前是否在登录页"""
        return (
            self.is_element_visible(self.LOGIN_BUTTON, timeout=3000)
            or "login" in self.page.url.lower()
        )

    def wait_for_login_success(self, timeout: int = 15000) -> bool:
        """等待登录成功（URL 跳转或出现首页元素）"""
        try:
            self.page.wait_for_url("**/index**", timeout=timeout)
            return True
        except Exception:
            try:
                return self.is_element_visible(self.HOME_INDICATOR, timeout=3000)
            except Exception:
                return False
