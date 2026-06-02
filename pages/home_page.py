"""
首页 — 费控管理平台首页
包含待办列表、统计卡片、右侧面板
"""
from pages.base_page import BasePage
from config.config import Config


class HomePage(BasePage):
    """费控管理平台首页"""

    def open(self):
        """打开首页"""
        self.navigate(Config.route("home"))

    # ── 页面验证 ──

    def verify_loaded(self):
        """验证首页加载完成"""
        self.wait_for_page_load()
        self.assert_text_visible("费控管理平台")
        return self

    # ── Tab 切换 ──

    def switch_to_tab(self, tab_name: str):
        """切换首页 Tab（待办/已办/我的申请/转发给我的/草稿箱）"""
        self.el_tab_switch(tab_name)

    def get_active_tab(self) -> str:
        """获取当前激活的 Tab 名称"""
        return self.el_tab_get_active()

    # ── 待办列表 ──

    def get_todo_count(self) -> int:
        """获取待办列表行数"""
        self.switch_to_tab("待办")
        return self.get_table_row_count()

    def search_in_todo(self, keyword: str):
        """在待办列表中搜索"""
        self.search_in_table(keyword)

    def open_todo_item(self, row: int):
        """打开第 row 行待办详情"""
        self.click_table_row(row)

    def get_todo_item(self, row: int) -> dict:
        """获取待办列表第 row 行的数据"""
        self.switch_to_tab("待办")
        data = self.get_table_row_data(row)
        columns = ["序号", "流程名称", "流程编号", "金额", "申请人", "申请日期"]
        return dict(zip(columns, data[1:])) if len(data) >= len(columns) else {}

    # ── 右侧面板 ──

    def get_right_panel_stats(self) -> dict:
        """
        获取右侧统计面板数据
        返回: {"流程中": int, "已归档": int, "本周": int, "本月": int, "本年": int}
        """
        body = self.page.locator("body").inner_text()
        import re

        def _extract(label: str) -> int:
            m = re.search(rf"{label}[^\d]*(\d+)", body)
            return int(m.group(1)) if m else 0

        return {
            "流程中": _extract("流程中"),
            "已归档": _extract("已归档"),
        }

    # ── 左侧导航 ──

    def get_sidebar_menus(self) -> list:
        """获取左侧全部菜单项"""
        return self.get_all_sidebar_menus()

    def navigate_to(self, menu_text: str):
        """通过左侧菜单导航到指定模块"""
        self.sidebar_click(menu_text)
        return self
