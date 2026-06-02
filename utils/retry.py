"""
重试装饰器
支持函数级和 pytest 用例级重试。
"""

import functools
import time
import logging
from typing import Type, Tuple, Callable

log = logging.getLogger(__name__)


def retry(
    times: int = 3,
    delay: float = 2.0,
    backoff: float = 1.0,
    exceptions: Tuple[Type[Exception], ...] = (AssertionError, Exception),
    logger: logging.Logger = None,
):
    """
    函数重试装饰器

    Args:
        times: 最大重试次数（不含首次执行）
        delay: 首次重试延迟（秒）
        backoff: 退避倍数（每次重试延迟 *= backoff）
        exceptions: 触发重试的异常类型
        logger: 日志记录器

    Example:
        @retry(times=3, delay=1, backoff=2)
        def flaky_api_call():
            ...
    """
    def decorator(func: Callable):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            _logger = logger or log
            current_delay = delay
            last_exc = None

            for attempt in range(times + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exc = e
                    if attempt < times:
                        _logger.warning(
                            f"[重试 {attempt + 1}/{times}] {func.__name__} "
                            f"失败: {e}，{current_delay:.1f}s 后重试"
                        )
                        time.sleep(current_delay)
                        current_delay *= backoff
                    else:
                        _logger.error(
                            f"[重试耗尽] {func.__name__} 重试 {times} 次后仍失败: {e}"
                        )
                        raise

            raise last_exc

        return wrapper
    return decorator


def retry_on_status(
    times: int = 2,
    delay: float = 1.0,
    status_codes: Tuple[int, ...] = (500, 502, 503, 504),
):
    """
    HTTP 状态码重试装饰器
    用于 API 调用函数，检查响应的 status_code

    Example:
        @retry_on_status(times=2)
        def call_api():
            return requests.get(...)
    """
    def decorator(func: Callable):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(times + 1):
                response = func(*args, **kwargs)
                if response.status_code in status_codes and attempt < times:
                    log.warning(
                        f"[HTTP重试 {attempt + 1}/{times}] "
                        f"状态码 {response.status_code}，{delay}s 后重试"
                    )
                    time.sleep(delay)
                else:
                    return response
            return response
        return wrapper
    return decorator
