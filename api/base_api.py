"""
BaseAPI — API 客户端基类
提供 HTTP 方法（GET/POST/PUT/DELETE/PATCH）、Session 复用、
SGW 网关签名、Token 认证、自动重试、响应校验等通用能力。
"""

import hashlib
import json
import logging
import time
import allure
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from typing import Optional, Dict, Any, Union


class BaseAPI:
    """API 客户端基类"""

    def __init__(
        self,
        base_url: str,
        timeout: int = 30,
        max_retries: int = 2,
        retry_backoff: float = 1.0,
        retry_statuses: tuple = (500, 502, 503, 504),
        sgw_salt: str = None,
    ):
        """
        Args:
            base_url: API 根地址，如 https://uat-ecs.mg-pen.com
            timeout: 请求超时（秒）
            max_retries: 失败重试次数
            retry_backoff: 重试退避因子
            retry_statuses: 触发重试的 HTTP 状态码
            sgw_salt: SGW 网关签名盐值，为空则跳过签名
        """
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.sgw_salt = sgw_salt
        self.logger = logging.getLogger("ui_api_model")

        # 创建 Session，启用连接池复用
        self.session = requests.Session()

        # 配置重试策略
        if max_retries > 0:
            retry_strategy = Retry(
                total=max_retries,
                backoff_factor=retry_backoff,
                status_forcelist=retry_statuses,
                allowed_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
            )
            adapter = HTTPAdapter(max_retries=retry_strategy)
            self.session.mount("http://", adapter)
            self.session.mount("https://", adapter)

        # 默认请求头
        self.headers: Dict[str, str] = {
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json",
        }

        # SGW 签名所需的 header 名
        self._sign_header = "X-SIGN"
        self._timestamp_header = "X-TIMESTAMP"

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # SGW 网关签名
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _compute_sign(self, endpoint: str, body_json: dict = None) -> Dict[str, str]:
        """
        计算 SGW 网关签名
        算法: md5(md5(path + body_string + salt) + timestamp)

        Returns:
            包含 X-SIGN、X-TIMESTAMP 的 dict
        """
        if not self.sgw_salt:
            return {}

        ts = int(time.time() * 1000)
        body_str = json.dumps(body_json, separators=(",", ":")) if body_json else ""
        step1 = hashlib.md5((endpoint + body_str + self.sgw_salt).encode()).hexdigest()
        sign = hashlib.md5((step1 + str(ts)).encode()).hexdigest()

        return {
            self._timestamp_header: str(ts),
            self._sign_header: sign,
        }

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 认证
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def set_token(self, token: str, token_type: str = "Bearer"):
        """设置认证 Token (Authorization header)"""
        self.set_header("Authorization", f"{token_type} {token}")

    def set_x_token(self, token: str):
        """设置 X-TOKEN header（ECS 系统认证方式）"""
        self.set_header("X-TOKEN", token)

    def set_header(self, key: str, value: str):
        """设置自定义请求头"""
        self.headers[key] = value
        self.session.headers.update({key: value})

    def set_cookies(self, cookies: Dict[str, str]):
        """设置 Cookies"""
        for key, value in cookies.items():
            self.session.cookies.set(key, value)

    def set_proxy(self, proxy_url: str):
        """设置代理"""
        self.session.proxies = {"http": proxy_url, "https": proxy_url}

    def clear_auth(self):
        """清除认证信息"""
        for key in ("Authorization", "X-TOKEN"):
            self.headers.pop(key, None)
            self.session.headers.pop(key, None)

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # HTTP 方法
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _url(self, endpoint: str) -> str:
        """拼接完整 URL"""
        ep = endpoint.lstrip("/")
        return f"{self.base_url}/{ep}"

    def _request(
        self,
        method: str,
        endpoint: str,
        headers: dict = None,
        params: dict = None,
        json_data: dict = None,
        data: Any = None,
        files: dict = None,
        timeout: int = None,
    ) -> requests.Response:
        """统一请求入口，带 Allure 步骤记录 & SGW 签名"""
        url = self._url(endpoint)
        merged_headers = {**self.headers, **(headers or {})}

        # 注入 SGW 签名
        if self.sgw_salt:
            sign_headers = self._compute_sign(endpoint, json_data)
            merged_headers.update(sign_headers)

        t = timeout or self.timeout

        with allure.step(f"{method} {endpoint}"):
            # ── 请求日志 ──
            req_info = f"{method} {url}"
            if params:
                req_info += f"\nParams: {json.dumps(params, ensure_ascii=False)}"
            if json_data:
                req_info += f"\nBody: {json.dumps(json_data, ensure_ascii=False)}"
            elif data:
                req_info += f"\nData: {str(data)[:500]}"
            self.logger.info(req_info)

            start = time.time()
            response = self.session.request(
                method=method,
                url=url,
                headers=merged_headers,
                params=params,
                json=json_data,
                data=data,
                files=files,
                timeout=t,
            )
            elapsed = int((time.time() - start) * 1000)

            # ── 提取 x-rid ──
            x_rid = response.headers.get("X-RID", response.headers.get("x-rid", "N/A"))

            # ── 响应日志 ──
            resp_body_preview = response.text[:1000] if response.text else "(empty)"
            resp_info = (
                f"{response.status_code} | {elapsed}ms | "
                f"x-rid: {x_rid} | size: {len(response.content)}b\n"
                f"{resp_body_preview}"
            )
            self.logger.info(f"RESP {resp_info}")

            # ── Allure 报告 ──
            allure.attach(
                f"Status: {response.status_code} | Time: {elapsed}ms\n"
                f"x-rid: {x_rid}\n"
                f"Size: {len(response.content)}b",
                name="Response Info",
                attachment_type=allure.attachment_type.TEXT,
            )
            allure.attach(
                req_info,
                name="Request",
                attachment_type=allure.attachment_type.TEXT,
            )
            allure.attach(
                resp_body_preview,
                name="Response Body",
                attachment_type=allure.attachment_type.JSON,
            )
            return response

    def get(
        self,
        endpoint: str,
        params: dict = None,
        headers: dict = None,
        timeout: int = None,
    ) -> requests.Response:
        return self._request("GET", endpoint, params=params, headers=headers, timeout=timeout)

    def post(
        self,
        endpoint: str,
        json: dict = None,
        data: Any = None,
        files: dict = None,
        headers: dict = None,
        params: dict = None,
        timeout: int = None,
    ) -> requests.Response:
        return self._request(
            "POST", endpoint,
            json_data=json, data=data, files=files,
            headers=headers, params=params, timeout=timeout,
        )

    def put(
        self,
        endpoint: str,
        json: dict = None,
        data: Any = None,
        headers: dict = None,
        timeout: int = None,
    ) -> requests.Response:
        return self._request(
            "PUT", endpoint, json_data=json, data=data, headers=headers, timeout=timeout
        )

    def delete(
        self,
        endpoint: str,
        headers: dict = None,
        params: dict = None,
        timeout: int = None,
    ) -> requests.Response:
        return self._request(
            "DELETE", endpoint, headers=headers, params=params, timeout=timeout
        )

    def patch(
        self,
        endpoint: str,
        json: dict = None,
        data: Any = None,
        headers: dict = None,
        timeout: int = None,
    ) -> requests.Response:
        return self._request(
            "PATCH", endpoint, json_data=json, data=data, headers=headers, timeout=timeout
        )

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 响应校验
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def assert_status(
        self,
        response: requests.Response,
        expected: Union[int, tuple],
        message: str = "",
    ):
        """断言 HTTP 状态码"""
        msg = message or f"期望状态码 {expected}，实际 {response.status_code}"
        if isinstance(expected, int):
            assert response.status_code == expected, msg
        else:
            assert response.status_code in expected, msg

    def assert_ok(self, response: requests.Response):
        """断言 2xx 成功"""
        self.assert_status(response, (200, 201, 204))

    def assert_json_contains(
        self,
        response: requests.Response,
        key: str,
        expected_value: Any = None,
    ):
        """断言响应 JSON 包含指定 key，可选校验值"""
        data = response.json()
        if isinstance(data, list):
            assert len(data) > 0, "响应 JSON 为空列表"
            data = data[0]

        assert key in data, (
            f"JSON 中缺少 key '{key}'，可用 keys: {list(data.keys())}"
        )
        if expected_value is not None:
            actual = data[key]
            assert actual == expected_value, (
                f"字段 '{key}' 期望值 {expected_value}，实际 {actual}"
            )

    def assert_json_list_not_empty(self, response: requests.Response):
        """断言响应 JSON 是非空列表"""
        data = response.json()
        assert isinstance(data, list), f"期望 list，实际 {type(data).__name__}"
        assert len(data) > 0, "响应列表为空"

    def assert_response_time(
        self,
        response: requests.Response,
        max_ms: int,
    ):
        """断言响应时间在阈值内"""
        elapsed = response.elapsed.total_seconds() * 1000
        assert elapsed <= max_ms, (
            f"响应时间 {elapsed:.0f}ms 超过阈值 {max_ms}ms"
        )

    def get_json_field(self, response: requests.Response, *path: str) -> Any:
        """
        链式获取响应 JSON 字段
        例: get_json_field(resp, "data", "list", "0", "name")
        """
        data = response.json()
        for key in path:
            if isinstance(data, list):
                try:
                    idx = int(key)
                    data = data[idx]
                except (ValueError, IndexError):
                    raise KeyError(f"路径 '{key}' 在列表中无效")
            elif isinstance(data, dict):
                if key not in data:
                    raise KeyError(
                        f"路径 '{key}' 不存在，可用 keys: {list(data.keys())}"
                    )
                data = data[key]
            else:
                raise TypeError(f"无法从 {type(data).__name__} 取值")
        return data

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 资源管理
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def close(self):
        """关闭 Session，释放连接"""
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
