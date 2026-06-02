"""
日志系统
支持控制台 + 文件双输出，自动注入用例名到日志上下文。
"""

import logging
import os
import sys
from datetime import datetime
from pathlib import Path


def setup_logger(
    name: str = "ui_api_model",
    log_dir: str = "logs",
    level: int = logging.DEBUG,
    console_level: int = logging.INFO,
    file_level: int = logging.DEBUG,
) -> logging.Logger:
    """
    创建日志记录器

    Args:
        name: 日志记录器名称
        log_dir: 日志文件目录
        level: 日志记录器基本级别
        console_level: 控制台输出级别
        file_level: 文件输出级别

    Returns:
        配置好的 Logger 实例
    """
    logger = logging.getLogger(name)
    logger.setLevel(level)

    # 避免重复添加 handler
    if logger.handlers:
        return logger

    # 日志格式
    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-5s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # ── 控制台 handler ──
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(console_level)
    console_handler.setFormatter(fmt)
    logger.addHandler(console_handler)

    # ── 文件 handler（每次运行覆盖，只保留最新）──
    os.makedirs(log_dir, exist_ok=True)
    file_path = Path(log_dir) / "latest.log"
    file_handler = logging.FileHandler(file_path, mode="w", encoding="utf-8")
    file_handler.setLevel(file_level)
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    return logger


def get_logger(name: str = "ui_api_model") -> logging.Logger:
    """获取或创建日志记录器（推荐使用）"""
    return setup_logger(name)
