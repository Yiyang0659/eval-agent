"""
报告生成模块
"""
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

REPORT_TEMPLATE = """# Sales Agent 评测报告

**评测版本：** {version}
**评测层级：** {tier}
**评测时间：** {timestamp}
**总用例数：** {total} | **通过：** {passed} | **失败：** {failed} | **通过率：** {pass_rate}

---

## 各模块通过率

{module_table}

{dimension_section}

## 失败用例详情

{failed_details}

## 待人工评审

{human_review}

---
*由 eval_runner 自动生成*
"""


def generate(results: list[dict], run_dir: Path, tier: str, version: str) -> Path:
    total = len(results)
    passed = sum(1 for r in results if r.get("pass") is True)
    failed = sum(1 for r in results if r.get("pass") is False)
    pass_rate = f"{passed/total*100:.1f}%" if total > 0 else "N/A"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 各模块通过率
    module_stats = defaultdict(lambda: {"total": 0, "passed": 0})
    for r in results:
        m = r.get("module", "未分类")
        module_stats[m]["total"] += 1
        if r.get("pass") is True:
            module_stats[m]["passed"] += 1

    module_rows = ["| 模块 | 通过 | 总数 | 通过率 |", "|---|---|---|---|"]
    for mod, stat in sorted(module_stats.items()):
        t, p = stat["total"], stat["passed"]
        rate = f"{p/t*100:.0f}%" if t > 0 else "N/A"
        status = "✅" if p == t else ("⚠️" if p/t >= 0.7 else "❌")
        module_rows.append(f"| {status} {mod} | {p} | {t} | {rate} |")
    module_table = "\n".join(module_rows)

    # L2 维度分析（可选）
    dimension_section = ""
    dim_results = [r for r in results if r.get("dimension")]
    if dim_results:
        dim_stats = defaultdict(lambda: {"scores": [], "passed": 0, "total": 0})
        for r in dim_results:
            d = r.get("dimension", "")
            dim_stats[d]["total"] += 1
            if r.get("pass") is True:
                dim_stats[d]["passed"] += 1
            if r.get("score") is not None:
                dim_stats[d]["scores"].append(r["score"])

        dim_rows = ["## 能力维度得分", "", "| 维度 | 平均分 | 通过率 |", "|---|---|---|"]
        for dim, stat in sorted(dim_stats.items()):
            avg = sum(stat["scores"]) / len(stat["scores"]) if stat["scores"] else 0
            rate = stat["passed"] / stat["total"] if stat["total"] > 0 else 0
            status = "✅" if avg >= 3.5 else "⚠️"
            dim_rows.append(f"| {status} {dim} | {avg:.1f}/5 | {rate*100:.0f}% |")
        dimension_section = "\n".join(dim_rows)

    # 失败用例详情
    failed_cases = [r for r in results if r.get("pass") is False]
    if failed_cases:
        failed_lines = []
        for r in failed_cases:
            failed_lines.append(f"### ❌ [{r['id']}] {r.get('test_name', '')}")
            failed_lines.append(f"- **模块：** {r.get('module', '')}")
            failed_lines.append(f"- **Query：** {r.get('query', '')[:150]}")
            failed_lines.append(f"- **Agent 回复：** {r.get('response', '')[:300]}")
            failed_lines.append(f"- **判断原因：** {r.get('reason', '')}")
            failed_lines.append("")
        failed_details = "\n".join(failed_lines)
    else:
        failed_details = "✅ 无失败用例"

    # 待人工用例
    human_cases = [r for r in results if r.get("pass") is None]
    if human_cases:
        human_lines = ["| ID | 测试名称 | 模块 |", "|---|---|---|"]
        for r in human_cases:
            human_lines.append(f"| {r['id']} | {r.get('test_name', '')} | {r.get('module', '')} |")
        human_review = "\n".join(human_lines)
    else:
        human_review = "无待人工评审用例"

    report_content = REPORT_TEMPLATE.format(
        version=version,
        tier=tier,
        timestamp=timestamp,
        total=total,
        passed=passed,
        failed=failed,
        pass_rate=pass_rate,
        module_table=module_table,
        dimension_section=dimension_section,
        failed_details=failed_details,
        human_review=human_review,
    )

    report_path = run_dir / "report.md"
    report_path.write_text(report_content, encoding="utf-8")
    return report_path
