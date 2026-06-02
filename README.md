# ECS 费控管理平台 — UI + API 自动化测试框架

基于 **Python + Playwright + Pytest + Allure** 的全栈自动化测试框架，覆盖费控管理平台 (UAT) 的 Web UI 和 API 测试。

---

## 技术栈

| 层 | 技术 |
|----|------|
| UI 自动化 | Playwright (POM 模式) |
| API 自动化 | Requests + Session 复用 |
| 测试框架 | Pytest + xdist 并行 |
| 报告 | Allure Report |
| 数据驱动 | YAML / JSON / CSV |
| 日志 | Python logging（双输出） |
| 重试 | @retry 装饰器 |

---

## 项目结构

```
ui-api-model/
├── pages/                  # Page Object Model
│   ├── base_page.py        # 基类（20+ 方法）
│   ├── home_page.py        # 首页
│   └── sidebar_page.py     # 侧边栏导航
├── api/                    # API 客户端
│   ├── base_api.py         # 基类（完整 HTTP + 认证 + 重试）
│   └── ecs_client.py       # ECS 费控系统 API 封装
├── config/
│   └── config.py           # 多环境配置（UAT/QA）
├── utils/                  # 工具模块
│   ├── logger.py           # 日志系统
│   ├── retry.py            # 重试装饰器
│   ├── data_loader.py      # 数据加载器
│   └── assertions.py       # 自定义断言
├── data/                   # 测试数据
│   ├── urls.yaml           # 路由配置
│   ├── test_users.yaml     # 测试账号
│   ├── expense_templates.yaml
│   └── expected_values.yaml
├── tests/
│   ├── api/test_smoke.py   # API 冒烟测试
│   ├── ui/test_smoke.py    # UI 冒烟测试（含参数化导航）
│   └── integration/        # 集成测试
├── conftest.py             # 全局 fixture
├── pytest.ini              # Pytest 配置
├── requirements.txt        # 依赖
└── README.md
```

---

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt
playwright install chromium

# 2. 运行 API 测试（不需要浏览器）
ENV=uat pytest tests/api/ -v

# 3. 运行 UI 测试（需要浏览器）
ENV=uat pytest tests/ui/ -v

# 4. 运行冒烟测试
pytest -m smoke -v

# 5. 并行运行全部
pytest -n auto

# 6. 生成 Allure 报告
pytest && allure serve allure-results
```

---

## BasePage 核心能力

| 类别 | 方法 |
|------|------|
| 导航等待 | `navigate`, `navigate_hash`, `wait_for_page_load`, `wait_for_element` |
| 元素操作 | `click`, `fill`, `select_option`, `get_text`, `get_texts` |
| 表格操作 | `get_table_row_count`, `get_table_cell`, `get_table_all_data`, `click_table_row`, `search_in_table` |
| Element UI | `el_select`, `el_date_picker`, `el_dialog_confirm`, `el_tab_switch`, `el_pagination`, `el_upload`, `el_cascader` |
| 断言辅助 | `assert_element_visible`, `assert_text_contains`, `assert_url_contains`, `assert_table_not_empty` |
| 侧边栏 | `sidebar_click`, `get_all_sidebar_menus` |

## BaseAPI 核心能力

| 类别 | 方法 |
|------|------|
| HTTP | `get`, `post`, `put`, `delete`, `patch` |
| 认证 | `set_token`, `set_cookies`, `set_header`, `clear_auth` |
| 重试 | 内置 urllib3 Retry（5xx 自动重试 2次） |
| 校验 | `assert_status`, `assert_ok`, `assert_json_contains`, `assert_json_list_not_empty` |
| 取值 | `get_json_field(resp, "data", "list", "0", "name")` |

---

## 环境切换

```bash
ENV=uat pytest        # UAT 环境
ENV=qa pytest         # QA 环境
```

环境配置在 `config/config.py` 中统一管理。

---

## 系统模块覆盖

| 模块 | Page Object | API Client |
|------|------------|------------|
| 首页 | ✅ HomePage | ✅ |
| 侧边栏 | ✅ SidebarPage | — |
| 事前申请 | ✅ SidebarPage.navigate | ✅ |
| 费用报销 | ✅ SidebarPage.navigate | ✅ ECSApiClient |
| 借款还款 | ✅ SidebarPage.navigate | ✅ |
| 推广管理 | ✅ SidebarPage.navigate | ✅ |
| 我的自助 | ✅ SidebarPage.navigate | ✅ |
| 费用报表 | ✅ SidebarPage.navigate | ✅ ECSApiClient |
| 业务规则配置 | ✅ SidebarPage.navigate | ✅ |
