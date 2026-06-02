"""
BasePage — 所有页面对象的基类
提供 Playwright 操作的统一封装，包括导航、等待、元素操作、
表格操作、Element UI 组件封装、断言辅助等。
"""

import time
import allure
from playwright.sync_api import Page, Locator, expect
from typing import Optional, List, Union


class BasePage:
    """页面基类"""

    def __init__(self, page: Page):
        self.page = page
        self._default_timeout = 15_000  # 默认等待 15 秒

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 导航与等待
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def navigate(self, url: str):
        """导航到指定 URL，自动等待 DOM 加载"""
        with allure.step(f"导航到: {url}"):
            self.page.goto(url, wait_until="domcontentloaded")

    def navigate_hash(self, hash_path: str):
        """
        SPA hash 路由跳转（如 /#/index → /#/apply）
        使用 page.evaluate 直接修改 location.hash，避免整页刷新
        """
        with allure.step(f"Hash 跳转: {hash_path}"):
            self.page.evaluate(f"location.hash = '{hash_path}'")
            self.wait_for_page_load()

    def wait_for_page_load(self, timeout: int = None):
        """等待页面网络空闲 + DOM 稳定"""
        t = timeout or self._default_timeout
        try:
            self.page.wait_for_load_state("networkidle", timeout=t)
        except Exception:
            # SPA 可能永远不会 networkidle，降级为 load
            self.page.wait_for_load_state("load", timeout=t)
        time.sleep(0.5)  # 让 Vue 渲染完成

    def wait_for_element(
        self, selector: str, timeout: int = None, state: str = "visible"
    ):
        """显式等待元素进入指定状态（visible/hidden/attached/detached）"""
        t = timeout or self._default_timeout
        self.page.locator(selector).wait_for(state=state, timeout=t)

    def wait_for_element_hidden(self, selector: str, timeout: int = None):
        """等待元素不可见"""
        self.wait_for_element(selector, timeout, state="hidden")

    def is_element_visible(self, selector: str, timeout: int = 3000) -> bool:
        """检查元素是否可见（短超时，用于条件判断）"""
        try:
            self.page.locator(selector).wait_for(state="visible", timeout=timeout)
            return True
        except Exception:
            return False

    def wait_for_spinner(self):
        """等待通用 loading 遮罩消失"""
        selectors = [".el-loading-mask", ".loading", ".spinner", "[role='progressbar']"]
        for sel in selectors:
            try:
                self.page.locator(sel).wait_for(
                    state="hidden", timeout=self._default_timeout
                )
            except Exception:
                pass

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 元素操作
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def click(self, selector: str, timeout: int = None):
        """点击元素（自动等待可见）"""
        with allure.step(f"点击: {selector}"):
            self.wait_for_element(selector, timeout)
            self.page.locator(selector).click()

    def dblclick(self, selector: str):
        """双击元素"""
        with allure.step(f"双击: {selector}"):
            self.wait_for_element(selector)
            self.page.locator(selector).dblclick()

    def fill(self, selector: str, text: str, clear_first: bool = True):
        """输入文本（默认先清空）"""
        with allure.step(f"输入 '{text[:30]}...' → {selector}" if len(text) > 30 else f"输入 '{text}' → {selector}"):
            self.wait_for_element(selector)
            loc = self.page.locator(selector)
            if clear_first:
                loc.clear()
            loc.fill(text)

    def type_slowly(self, selector: str, text: str, delay: int = 100):
        """逐字输入（模拟真实用户）"""
        self.wait_for_element(selector)
        loc = self.page.locator(selector)
        loc.clear()
        for char in text:
            loc.type(char, delay=delay)

    def select_option(self, selector: str, value: str = None, label: str = None):
        """下拉选择（select 元素）"""
        with allure.step(f"选择: {value or label} → {selector}"):
            self.wait_for_element(selector)
            loc = self.page.locator(selector)
            if value:
                loc.select_option(value=value)
            elif label:
                loc.select_option(label=label)

    def get_text(self, selector: str) -> str:
        """获取单个元素文本"""
        self.wait_for_element(selector)
        return self.page.locator(selector).inner_text()

    def get_texts(self, selector: str) -> List[str]:
        """获取多个元素的文本列表"""
        self.wait_for_element(selector)
        return self.page.locator(selector).all_inner_texts()

    def get_input_value(self, selector: str) -> str:
        """获取 input/textarea 当前值"""
        self.wait_for_element(selector)
        return self.page.locator(selector).input_value()

    def get_attribute(self, selector: str, attr: str) -> Optional[str]:
        """获取元素属性"""
        self.wait_for_element(selector)
        return self.page.locator(selector).get_attribute(attr)

    def count_elements(self, selector: str) -> int:
        """统计匹配元素数量"""
        return self.page.locator(selector).count()

    def hover(self, selector: str):
        """鼠标悬停"""
        self.wait_for_element(selector)
        self.page.locator(selector).hover()

    def scroll_to_element(self, selector: str):
        """滚动到元素可见"""
        self.page.locator(selector).scroll_into_view_if_needed()

    def press_key(self, selector: str, key: str):
        """按键（如 Enter、Escape）"""
        self.page.locator(selector).press(key)

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 表格操作
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def get_table_row_count(self, table_selector: str = ".el-table") -> int:
        """获取表格数据行数（不含表头）"""
        self.wait_for_table_loaded(table_selector)
        return self.page.locator(f"{table_selector} .el-table__body-wrapper tbody tr").count()

    def get_table_cell(
        self, row: int, col: int, table_selector: str = ".el-table"
    ) -> str:
        """获取表格指定单元格文本（row/col 从 1 开始）"""
        self.wait_for_table_loaded(table_selector)
        cell = self.page.locator(
            f"{table_selector} .el-table__body-wrapper tbody tr:nth-child({row}) td:nth-child({col})"
        )
        return cell.inner_text()

    def get_table_row_data(
        self, row: int, table_selector: str = ".el-table"
    ) -> List[str]:
        """获取表格某行的全部列数据"""
        self.wait_for_table_loaded(table_selector)
        cells = self.page.locator(
            f"{table_selector} .el-table__body-wrapper tbody tr:nth-child({row}) td"
        )
        return [cells.nth(i).inner_text() for i in range(cells.count())]

    def get_table_all_data(
        self, table_selector: str = ".el-table"
    ) -> List[List[str]]:
        """获取表格全部数据，返回二维数组"""
        row_count = self.get_table_row_count(table_selector)
        return [self.get_table_row_data(i + 1, table_selector) for i in range(row_count)]

    def click_table_row(
        self, row: int, table_selector: str = ".el-table", col: int = 1
    ):
        """点击表格某行某列（默认第1列，通常包含链接）"""
        with allure.step(f"点击表格第 {row} 行"):
            self.wait_for_table_loaded(table_selector)
            cell = self.page.locator(
                f"{table_selector} .el-table__body-wrapper tbody tr:nth-child({row}) td:nth-child({col})"
            )
            cell.click()

    def click_table_action(
        self, row: int, action_text: str, table_selector: str = ".el-table"
    ):
        """点击表格行的操作按钮（如"查看"、"编辑"、"删除"）"""
        self.wait_for_table_loaded(table_selector)
        row_loc = self.page.locator(
            f"{table_selector} .el-table__body-wrapper tbody tr:nth-child({row})"
        )
        row_loc.locator(f"text={action_text}").click()

    def wait_for_table_loaded(self, table_selector: str = ".el-table", timeout: int = None):
        """等待表格数据加载完成"""
        t = timeout or self._default_timeout
        try:
            self.page.locator(f"{table_selector} .el-table__body-wrapper").wait_for(
                timeout=t
            )
            # 等待 loading 遮罩消失
            self.page.locator(f"{table_selector} .el-loading-mask").wait_for(
                state="hidden", timeout=t
            )
        except Exception:
            pass  # 可能没有 loading 遮罩

    def search_in_table(self, keyword: str):
        """在表格搜索栏输入关键词并搜索"""
        search_input = ".el-table__header-wrapper input[placeholder*='搜索']"
        if not self.is_element_visible(search_input, timeout=2000):
            search_input = ".search-input input"
        if not self.is_element_visible(search_input, timeout=2000):
            search_input = "input[placeholder*='搜索'], input[placeholder*='search'], input[placeholder*='关键词']"
        self.fill(search_input, keyword)
        self.press_key(search_input, "Enter")
        self.wait_for_table_loaded()

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # Element UI 组件封装
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def el_select(self, label: str, option_text: str):
        """
        Element UI 下拉选择器
        label: 表单项的标签文字（如 "费用类型"）
        option_text: 要选择的选项文字
        """
        with allure.step(f"EL-select: {label} → {option_text}"):
            # 点击输入框触发下拉
            form_item = self.page.locator(
                f".el-form-item:has-text('{label}')"
            )
            form_item.locator(".el-select input").click()
            self.page.wait_for_timeout(300)

            # 在可见的下拉列表中点击选项
            option = self.page.locator(
                f".el-select-dropdown:not(.is-hidden) .el-select-dropdown__item:has-text('{option_text}')"
            )
            option.click()
            self.page.wait_for_timeout(300)

    def el_date_picker(self, label: str, date_str: str):
        """
        Element UI 日期选择器
        label: 表单项标签
        date_str: 日期字符串，格式如 '2024-01-15'
        """
        with allure.step(f"EL-date-picker: {label} → {date_str}"):
            form_item = self.page.locator(
                f".el-form-item:has-text('{label}')"
            )
            input_el = form_item.locator(".el-date-editor input")
            input_el.click()
            self.page.wait_for_timeout(300)
            input_el.fill(date_str)
            self.press_key(f".el-form-item:has-text('{label}') input", "Enter")
            self.page.wait_for_timeout(300)

    def el_date_range(self, label: str, start: str, end: str):
        """Element UI 日期范围选择器"""
        with allure.step(f"EL-date-range: {label} {start} ~ {end}"):
            form_item = self.page.locator(
                f".el-form-item:has-text('{label}')"
            )
            inputs = form_item.locator(".el-date-editor input")
            inputs.nth(0).fill(start)
            inputs.nth(1).fill(end)
            self.press_key(f".el-form-item:has-text('{label}') input:last-child", "Enter")

    def el_dialog_confirm(self, button_text: str = "确定"):
        """Element UI 弹窗点击确认按钮"""
        with allure.step("确认弹窗"):
            dialog = self.page.locator(".el-dialog:visible")
            dialog.locator(f"button:has-text('{button_text}')").click()
            # 等待弹窗关闭
            dialog.wait_for(state="hidden", timeout=5000)

    def el_dialog_cancel(self, button_text: str = "取消"):
        """Element UI 弹窗点击取消"""
        with allure.step("取消弹窗"):
            dialog = self.page.locator(".el-dialog:visible")
            dialog.locator(f"button:has-text('{button_text}')").click()

    def el_dialog_close(self):
        """点击弹窗右上角 X 关闭"""
        self.page.locator(".el-dialog__headerbtn").click()

    def el_message_close(self):
        """关闭 El Message 提示"""
        try:
            self.page.locator(".el-message .el-icon-close").click(timeout=3000)
        except Exception:
            pass

    def el_tab_switch(self, tab_name: str):
        """Element UI Tab 切换"""
        with allure.step(f"切换 Tab: {tab_name}"):
            tab = self.page.locator(f".el-tabs__item:has-text('{tab_name}')")
            tab.click()
            self.page.wait_for_timeout(500)

    def el_tab_get_active(self) -> str:
        """获取当前激活的 Tab 名称"""
        return self.page.locator(".el-tabs__item.is-active").inner_text()

    def el_pagination(self, action: str, value: int = None):
        """
        Element UI 分页操作
        action: 'next' | 'prev' | 'page' (需要 value) | 'size' (需要 value)
        """
        with allure.step(f"分页: {action}" + (f" → {value}" if value else "")):
            if action == "next":
                self.page.locator(".el-pagination button.btn-next").click()
            elif action == "prev":
                self.page.locator(".el-pagination button.btn-prev").click()
            elif action == "page":
                self.page.locator(
                    f".el-pager li.number:has-text('{value}')"
                ).click()
            elif action == "size":
                # 切换每页条数
                self.page.locator(".el-pagination__sizes .el-select input").click()
                self.page.wait_for_timeout(300)
                self.page.locator(
                    f".el-select-dropdown:not(.is-hidden) li:has-text('{value}条/页')"
                ).click()
            self.wait_for_table_loaded()

    def el_upload(self, label: str, file_path: str):
        """Element UI 文件上传"""
        with allure.step(f"上传文件: {label} → {file_path}"):
            form_item = self.page.locator(
                f".el-form-item:has-text('{label}')"
            )
            upload_input = form_item.locator("input[type='file']")
            upload_input.set_input_files(file_path)

    def el_cascader(self, label: str, path: List[str]):
        """Element UI 级联选择器"""
        with allure.step(f"EL-cascader: {label} → {' > '.join(path)}"):
            form_item = self.page.locator(
                f".el-form-item:has-text('{label}')"
            )
            form_item.locator(".el-cascader input").click()
            self.page.wait_for_timeout(300)
            for i, item in enumerate(path):
                menu = self.page.locator(
                    f".el-cascader-menu:nth-child({i + 1})"
                )
                menu.locator(f".el-cascader-node:has-text('{item}')").click()

    def el_radio(self, label: str, choice: str):
        """Element UI 单选框"""
        form_item = self.page.locator(f".el-form-item:has-text('{label}')")
        form_item.locator(f".el-radio:has-text('{choice}')").click()

    def el_checkbox(self, label: str, check: bool = True):
        """Element UI 复选框"""
        form_item = self.page.locator(f".el-form-item:has-text('{label}')")
        cb = form_item.locator(".el-checkbox__input")
        if check:
            cb.check()
        else:
            cb.uncheck()

    def el_switch(self, label: str, on: bool = True):
        """Element UI 开关"""
        form_item = self.page.locator(f".el-form-item:has-text('{label}')")
        switch = form_item.locator(".el-switch")
        current = "is-checked" in (switch.get_attribute("class") or "")
        if current != on:
            switch.click()

    def el_tree_select(self, tree_text: str, expand_all: bool = True):
        """Element UI 树形控件 — 选中节点"""
        if expand_all:
            # 展开全部节点
            self.page.locator(".el-tree .el-tree-node__expand-icon").click()
        tree_item = self.page.locator(
            f".el-tree-node__label:has-text('{tree_text}')"
        )
        tree_item.click()

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # Sidebar / 导航
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def sidebar_click(self, menu_text: str, sub_menu_text: str = None):
        """
        侧边栏菜单点击
        menu_text: 一级菜单文字
        sub_menu_text: 二级菜单文字（可选）
        """
        with allure.step(f"菜单: {menu_text}" + (f" → {sub_menu_text}" if sub_menu_text else "")):
            # 先找 SubMenu（可展开的一级）
            sub = self.page.locator(
                f".el-submenu:has(.el-submenu__title:has-text('{menu_text}'))"
            )
            if sub.count() > 0:
                # 展开 SubMenu
                sub.locator(".el-submenu__title").click()
                self.page.wait_for_timeout(300)

            if sub_menu_text:
                # 点击二级菜单
                self.page.locator(
                    f".el-menu-item:has-text('{sub_menu_text}')"
                ).click()
            else:
                # 点击一级菜单
                item = self.page.locator(
                    f".el-menu-item:has-text('{menu_text}'):visible"
                )
                if item.count() == 0:
                    # 可能本身就是 SubMenu 但不需要二级
                    item = self.page.locator(
                        f".el-submenu__title:has-text('{menu_text}')"
                    )
                item.click()

            self.wait_for_page_load()

    def get_all_sidebar_menus(self) -> List[str]:
        """获取左侧菜单全部可见项文本"""
        menus = self.page.locator(
            ".el-menu-item:visible, .el-submenu__title:visible"
        )
        return menus.all_inner_texts()

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 断言辅助
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def assert_element_visible(self, selector: str, message: str = ""):
        """断言元素可见"""
        self.wait_for_element(selector)
        expect(self.page.locator(selector)).to_be_visible()

    def assert_element_hidden(self, selector: str, message: str = ""):
        """断言元素不可见"""
        expect(self.page.locator(selector)).to_be_hidden()

    def assert_text_visible(self, text: str):
        """断言页面包含指定文本"""
        expect(self.page.locator(f"text={text}")).to_be_visible()

    def assert_text_contains(self, text: str):
        """断言页面包含指定文本（可能不在视口内）"""
        expect(self.page.locator(f"body")).to_contain_text(text)

    def assert_url_contains(self, path: str):
        """断言当前 URL 包含指定路径"""
        expect(self.page).to_have_url(f"**{path}**")

    def assert_title_contains(self, text: str):
        """断言页面标题包含指定文字"""
        expect(self.page).to_have_title(f"**{text}**")

    def assert_input_value(self, selector: str, expected: str):
        """断言输入框值"""
        expect(self.page.locator(selector)).to_have_value(expected)

    def assert_table_not_empty(self, table_selector: str = ".el-table"):
        """断言表格至少有一行数据"""
        self.wait_for_table_loaded(table_selector)
        rows = self.get_table_row_count(table_selector)
        if rows == 0:
            # 尝试等待 loading 后再检查
            self.page.wait_for_timeout(2000)
            rows = self.get_table_row_count(table_selector)
        assert rows > 0, (
            f"表格 {table_selector} 没有数据行" if not hasattr(self, '_assert_msg')
            else getattr(self, '_assert_msg', f"表格 {table_selector} 没有数据行")
        )

    def assert_table_has_row_with_text(
        self, text: str, table_selector: str = ".el-table"
    ):
        """断言表格中至少有一行包含指定文本"""
        self.wait_for_table_loaded(table_selector)
        body = self.page.locator(
            f"{table_selector} .el-table__body-wrapper tbody"
        )
        expect(body).to_contain_text(text)

    def assert_toast_message(self, expected_text: str, timeout: int = 5000):
        """断言出现 El Message 提示"""
        msg = self.page.locator(
            f".el-message:has-text('{expected_text}')"
        )
        expect(msg).to_be_visible(timeout=timeout)

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 通用工具
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def screenshot(self, name: str = None):
        """截图并附加到 Allure + 保存到 screenshots/"""
        import os
        path = f"screenshots/{name or 'screenshot'}_{int(time.time() * 1000)}.png"
        os.makedirs("screenshots", exist_ok=True)
        self.page.screenshot(path=path, full_page=True)
        allure.attach.file(
            path,
            name=name or "Screenshot",
            attachment_type=allure.attachment_type.PNG,
        )
        return path

    def get_current_url(self) -> str:
        return self.page.url

    def get_current_hash(self) -> str:
        """获取当前 hash 路由"""
        return self.page.evaluate("location.hash")

    def reload(self):
        """刷新页面"""
        self.page.reload()
        self.wait_for_page_load()

    def execute_script(self, script: str, *args):
        """执行 JS 脚本"""
        return self.page.evaluate(script)

    def accept_alert(self):
        """接受浏览器弹窗"""
        self.page.on("dialog", lambda dialog: dialog.accept())

    def dismiss_alert(self):
        """取消浏览器弹窗"""
        self.page.on("dialog", lambda dialog: dialog.dismiss())
