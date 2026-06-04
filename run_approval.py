#!/usr/bin/env python3
"""
ECS 审批引擎 CLI — 批量审批入口

用法:
    .venv/bin/python run_approval.py TRAP001              # 单个
    .venv/bin/python run_approval.py TRAP001 TRAP002      # 多个
    .venv/bin/python run_approval.py TRAP001 -u 229876 -p 229876
    .venv/bin/python run_approval.py -f bills.yaml        # YAML 配置

YAML 格式:
    query_user: {employeeNo: "229876", password: "229876"}
    bills:
      - "TRAP001"                           # 默认用户
      - billNo: "TRAP002"                   # 单号覆盖查询用户
        queryUser: "226321"
        queryPwd: "xxx"
    groups:                                  # 按用户分组（推荐）
      - user: {employeeNo: "226321", password: "xxx"}
        bills: ["TRAP003", "TRAP004"]
"""

import argparse
import functools
import os
import sys

print = functools.partial(print, flush=True)

import yaml

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from utils.approval_engine import ApprovalEngine, DEFAULT_QUERY_USER_NO, DEFAULT_QUERY_USER_PWD


def load_yaml_file(filepath: str) -> dict:
    if not os.path.isfile(filepath):
        print(f"\n❌ 文件不存在: {filepath}")
        sys.exit(1)
    with open(filepath, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not data:
        print("\n❌ YAML 文件为空")
        sys.exit(1)
    if "bills" not in data:
        print("\n❌ YAML 文件缺少 bills 字段")
        sys.exit(1)
    return data


def build_bill_list_from_yaml(data: dict) -> tuple:
    q = data.get("query_user", {})
    user_no = str(q.get("employeeNo", DEFAULT_QUERY_USER_NO))
    user_pwd = str(q.get("password", DEFAULT_QUERY_USER_PWD))

    bills = []

    for item in data.get("bills", []):
        if isinstance(item, str):
            bills.append(item)
        elif isinstance(item, dict) and "billNo" in item:
            bills.append(item)
        else:
            print(f"  ⚠️ 跳过无效条目: {item}")

    for group in data.get("groups", []):
        gu = group.get("user", {})
        gu_no = str(gu.get("employeeNo", user_no))
        gu_pwd = str(gu.get("password", user_pwd))
        for b in group.get("bills", []):
            if isinstance(b, str):
                bills.append({"billNo": b, "queryUser": gu_no, "queryPwd": gu_pwd})
            elif isinstance(b, dict) and "billNo" in b:
                item = dict(b)
                item.setdefault("queryUser", gu_no)
                item.setdefault("queryPwd", gu_pwd)
                bills.append(item)

    if not bills:
        print("\n❌ bills 列表为空")
        sys.exit(1)
    return bills, user_no, user_pwd


def main():
    parser = argparse.ArgumentParser(
        description="ECS 审批引擎",
        usage="%(prog)s <单号> [单号...] [-u 工号] [-p 密码] [-f YAML文件]",
    )
    parser.add_argument("bills", nargs="*")
    parser.add_argument("-u", "--user", default=None)
    parser.add_argument("-p", "--password", default=None)
    parser.add_argument("-f", "--file", default=None)
    args = parser.parse_args()

    if args.file:
        print(f"📄 读取配置文件: {args.file}")
        data = load_yaml_file(args.file)
        bills, user_no, user_pwd = build_bill_list_from_yaml(data)
        print(f"📋 {len(bills)} 个单号 | 默认查询用户: {user_no}")
    elif args.bills:
        bills = args.bills
        user_no = args.user or DEFAULT_QUERY_USER_NO
        user_pwd = args.password or DEFAULT_QUERY_USER_PWD
        print(f"📋 {len(bills)} 个单号 | 查询用户: {user_no}")
    else:
        yaml_path = os.path.join(PROJECT_ROOT, "bills.yaml")
        if os.path.isfile(yaml_path):
            print(f"📄 自动读取: bills.yaml")
            data = load_yaml_file(yaml_path)
            bills, user_no, user_pwd = build_bill_list_from_yaml(data)
            print(f"📋 {len(bills)} 个单号 | 默认查询用户: {user_no}")
        else:
            print("❌ 未提供单号，用法: python run_approval.py <单号> [单号...]")
            sys.exit(1)

    engine = ApprovalEngine()
    result = engine.auto_approve_batch(bills=bills, default_user_no=user_no, default_user_pwd=user_pwd)
    sys.exit(0 if result["failed"] == 0 else 1)


if __name__ == "__main__":
    main()
