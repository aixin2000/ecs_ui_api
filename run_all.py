#!/usr/bin/env python3
"""ECS 费控平台全量测试运行脚本
用法:
    python run_all.py               # 全量（API → UI）→ 生成 Allure 报告
    python run_all.py --api         # 只跑 API
    python run_all.py --ui          # 只跑 UI
    python run_all.py --report      # 跳过测试，直接用已有结果生成报告
    python run_all.py --open        # 生成报告并打开浏览器
"""

import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).parent
RESULTS_DIR = ROOT / "allure-results"
REPORT_DIR = ROOT / "allure-report"


def run(cmd: str, label: str) -> int:
    print(f"\n{'=' * 60}")
    print(f"  {label}")
    print(f"{'=' * 60}")
    result = subprocess.run(cmd, shell=True, cwd=str(ROOT))
    return result.returncode


def clean_results():
    """每次运行前清理旧产物，只保留最新"""
    for d in [RESULTS_DIR, ROOT / "screenshots", ROOT / "logs"]:
        if d.exists():
            shutil.rmtree(d)
            print(f"  🧹 已清理旧的 {d.name}")


def generate_report(open_browser: bool = False):
    """用 allure CLI 生成 HTML 报告"""
    if not RESULTS_DIR.exists() or not list(RESULTS_DIR.iterdir()):
        print("  ⚠️ allure-results 为空，跳过报告生成")
        return

    # 如果有旧报告先删掉
    if REPORT_DIR.exists():
        shutil.rmtree(REPORT_DIR)

    print(f"\n{'=' * 60}")
    print("  生成 Allure HTML 报告")
    print(f"{'=' * 60}")

    result = subprocess.run(
        f"allure generate {RESULTS_DIR} -o {REPORT_DIR} --clean",
        shell=True, cwd=str(ROOT), capture_output=True, text=True
    )
    if result.returncode == 0:
        report_index = REPORT_DIR / "index.html"
        print(f"  ✅ 报告已生成: {report_index}")
        if open_browser:
            webbrowser.open(str(report_index))
            print("  🌐 已在浏览器中打开报告")
    else:
        print(f"  ❌ 报告生成失败:\n{result.stderr}")


def main():
    args = sys.argv[1:]

    # 只生成报告，不跑测试
    if "--report" in args:
        generate_report(open_browser="--open" in args)
        return 0

    # 清理 & 开跑
    clean_results()

    run_all = not args or "--all" in args
    results = {}

    if run_all or "--api" in args:
        code = run(
            ".venv/bin/python -m pytest tests/api/ -v --tb=short -n 0 --alluredir=allure-results",
            "API 测试",
        )
        results["API"] = code

    if run_all or "--ui" in args:
        code = run(
            ".venv/bin/python -m pytest tests/ui/ -v --tb=short -n 0 --alluredir=allure-results",
            "UI 测试",
        )
        results["UI"] = code

    if not results:
        results["ALL"] = run(
            ".venv/bin/python -m pytest tests/ -v --tb=short -n 0 --alluredir=allure-results",
            "全量测试",
        )

    # 汇总
    print(f"\n{'=' * 60}")
    print("  结果汇总")
    print(f"{'=' * 60}")
    for name, code in results.items():
        status = "✅ 通过" if code == 0 else f"❌ 失败 (exit={code})"
        print(f"  {name}: {status}")

    # 自动生成 Allure 报告
    generate_report(open_browser="--open" in args)

    return max(results.values()) if results else 0


if __name__ == "__main__":
    sys.exit(main())
