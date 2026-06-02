"""
侧边栏页面 — 左侧导航菜单的通用封装
所有页面都可混入此对象来操作导航
"""
from pages.base_page import BasePage


class SidebarPage(BasePage):
    """侧边栏导航"""

    # ── 菜单项常量 ──

    MENU_PRE_APPROVAL = "事前申请"
    MENU_EXPENSE_REIMBURSE = "费用报销"
    MENU_LOAN_REPAY = "借款还款"
    MENU_PROMOTION = "推广管理"
    MENU_SELF_SERVICE = "我的自助"
    MENU_REPORT = "费用报表"
    MENU_RULE_CONFIG = "业务规则配置"

    # 推广管理 子菜单
    SUBMENU_WUFANGJIA = "无方家推广厂"

    # ── 导航方法 ──

    def go_to_home(self):
        self.sidebar_click("首页")
        return self

    def go_to_pre_approval(self):
        self.sidebar_click(self.MENU_PRE_APPROVAL)
        return self

    def go_to_expense_reimburse(self):
        self.sidebar_click(self.MENU_EXPENSE_REIMBURSE)
        return self

    def go_to_travel_apply(self):
        """顶部 Tab: 差旅申请"""
        self.page.locator("text=差旅申请").click()
        self.wait_for_page_load()
        return self

    def go_to_travel_reimburse(self):
        """顶部 Tab: 差旅报销"""
        self.page.locator("text=差旅报销").click()
        self.wait_for_page_load()
        return self

    def go_to_loan_repay(self):
        self.sidebar_click(self.MENU_LOAN_REPAY)
        return self

    def go_to_promotion(self):
        self.sidebar_click(self.MENU_PROMOTION)
        return self

    def go_to_wufangjia(self):
        self.sidebar_click(self.MENU_PROMOTION, self.SUBMENU_WUFANGJIA)
        return self

    def go_to_self_service(self):
        self.sidebar_click(self.MENU_SELF_SERVICE)
        return self

    def go_to_report(self):
        self.sidebar_click(self.MENU_REPORT)
        return self

    def go_to_rule_config(self):
        self.sidebar_click(self.MENU_RULE_CONFIG)
        return self

    # ── 菜单验证 ──

    def verify_all_menus_present(self):
        """验证所有一级菜单都存在"""
        expected = [
            self.MENU_PRE_APPROVAL,
            self.MENU_EXPENSE_REIMBURSE,
            self.MENU_LOAN_REPAY,
            self.MENU_PROMOTION,
            self.MENU_SELF_SERVICE,
            self.MENU_REPORT,
            self.MENU_RULE_CONFIG,
        ]
        actual = self.get_all_sidebar_menus()
        for menu in expected:
            assert menu in actual, f"菜单 '{menu}' 不在侧边栏中: {actual}"
        return self

    def is_menu_active(self, menu_text: str) -> bool:
        """检查某个菜单是否处于激活状态"""
        item = self.page.locator(
            f".el-menu-item.is-active:has-text('{menu_text}')"
        )
        return item.count() > 0
