"""
测试数据加载器
支持 JSON / YAML / CSV / ENV 多格式数据加载。
"""

import json
import os
import csv
from pathlib import Path
from typing import Any, Dict, List, Optional

# 项目根目录 = data_loader 的上上级
PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"


def load_json(filename: str, data_dir: str = None) -> Any:
    """
    加载 JSON 文件

    Args:
        filename: 文件名（如 'test_users.json'），相对 data/ 目录
        data_dir: 自定义数据目录，默认 data/

    Returns: 解析后的 Python 对象
    """
    path = (Path(data_dir) if data_dir else DATA_DIR) / filename
    if not path.exists():
        raise FileNotFoundError(f"数据文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_yaml(filename: str, data_dir: str = None) -> Any:
    """
    加载 YAML 文件

    注意：需要 pip install pyyaml
    """
    try:
        import yaml
    except ImportError:
        raise ImportError("请先安装 PyYAML: pip install pyyaml")

    path = (Path(data_dir) if data_dir else DATA_DIR) / filename
    if not path.exists():
        raise FileNotFoundError(f"数据文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _load_yaml_safe(filename: str, data_dir: str = None) -> Any:
    """安全的 YAML 加载（无 PyYAML 时降级为 JSON）"""
    path = (Path(data_dir) if data_dir else DATA_DIR) / filename
    if not path.exists():
        raise FileNotFoundError(f"数据文件不存在: {path}")

    ext = path.suffix.lower()
    if ext in (".yaml", ".yml"):
        try:
            import yaml
            with open(path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f)
        except ImportError:
            # 降级：尝试 JSON 格式
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    elif ext == ".json":
        return load_json(filename, data_dir)
    else:
        raise ValueError(f"不支持的文件格式: {ext}")


def load_csv(
    filename: str, data_dir: str = None, as_dict: bool = True
) -> List[Any]:
    """
    加载 CSV 文件

    Args:
        filename: 文件名
        data_dir: 自定义数据目录
        as_dict: True 返回 dict 列表（首行作 key），False 返回行列表

    Returns: 数据行列表
    """
    path = (Path(data_dir) if data_dir else DATA_DIR) / filename
    if not path.exists():
        raise FileNotFoundError(f"数据文件不存在: {path}")

    with open(path, "r", encoding="utf-8-sig") as f:
        if as_dict:
            reader = csv.DictReader(f)
            return list(reader)
        else:
            reader = csv.reader(f)
            return list(reader)


def load_data(filename: str, data_dir: str = None) -> Any:
    """
    通用数据加载（自动识别格式）

    Args:
        filename: 文件名，支持 .json / .yaml / .yml / .csv
        data_dir: 自定义数据目录

    Returns: 解析后的数据
    """
    ext = Path(filename).suffix.lower()
    if ext in (".yaml", ".yml"):
        return _load_yaml_safe(filename, data_dir)
    elif ext == ".json":
        return load_json(filename, data_dir)
    elif ext == ".csv":
        return load_csv(filename, data_dir)
    else:
        raise ValueError(f"不支持的文件格式: {ext}")


def get_data_path(filename: str, data_dir: str = None) -> Path:
    """获取数据文件的完整路径"""
    return (Path(data_dir) if data_dir else DATA_DIR) / filename


def data_file_exists(filename: str, data_dir: str = None) -> bool:
    """检查数据文件是否存在"""
    return get_data_path(filename, data_dir).exists()
