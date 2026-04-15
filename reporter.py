"""
报告生成模块
"""
import json
import pandas as pd
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def _bar(rate: float, width: int = 20) -> str:
    filled = round(rate * width)
    return f"`{'█' * filled}{'░' * (width - filled)}` {rate*100:.1f}%"


def _percentile(values: list[float], p: int) -> float:
    if not values:
        return 0.0
    sorted_v = sorted(values)
    idx = max(0, int(len(sorted_v) * p / 100) - 1)
    return sorted_v[idx]


def _pick_by_reason(failed: list[dict], top_n: int = 8) -> list[dict]:
    """
    按失败原因分类，每个高频原因分类各取 1 条最有代表性的用例。
    保证高频失败原因都能在 badcase 里看到。
    """
    reason_groups: dict[str, list[dict]] = defaultdict(list)
    for r in failed:
        key = (r.get("reason") or "未知")[:50].strip()
        reason_groups[key].append(r)

    # 按频次降序
    sorted_groups = sorted(reason_groups.items(), key=lambda x: -len(x[1]))

    picked: list[dict] = []
    for _, group in sorted_groups[:top_n]:
        # 优先 LLM judge（原因更详细）
        best = sorted(group, key=lambda r: 0 if r.get("judge_type") == "llm" else 1)[0]
        picked.append(best)

    return picked


def generate(
    results: list[dict],
    run_dir: Path,
    tier: str,
    version: str,
    token_usage: dict | None = None,
) -> Path:
    total = len(results)
    passed = sum(1 for r in results if r.get("pass") is True)
    failed = sum(1 for r in results if r.get("pass") is False)
    human = total - passed - failed
    pass_rate = passed / total if total > 0 else 0
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 耗时统计
    elapsed_vals = [r["elapsed_s"] for r in results if r.get("elapsed_s") is not None]
    avg_elapsed = sum(elapsed_vals) / len(elapsed_vals) if elapsed_vals else 0
    p50_elapsed = _percentile(elapsed_vals, 50)
    p95_elapsed = _percentile(elapsed_vals, 95)
    max_elapsed = max(elapsed_vals) if elapsed_vals else 0
    total_elapsed = sum(elapsed_vals)

    # 任务完成度（completion_rate，仅 LLM judge 有）
    cr_vals = [r["completion_rate"] for r in results if r.get("completion_rate") is not None]
    avg_cr = sum(cr_vals) / len(cr_vals) if cr_vals else None

    lines: list[str] = []

    # ── 标题 & 总览 ───────────────────────────────────────────────
    lines += [
        "# Sales Agent 评测报告",
        "",
        f"| 项目 | 值 |",
        f"|---|---|",
        f"| 评测版本 | {version} |",
        f"| 评测层级 | {tier} |",
        f"| 评测时间 | {timestamp} |",
        f"| 总用例 | {total} |",
        f"| 通过 / 失败 / 待人工 | {passed} / {failed} / {human} |",
        f"| **总通过率** | **{pass_rate*100:.1f}%** |",
    ]
    if avg_cr is not None:
        lines.append(f"| 任务完成度（avg） | {avg_cr*100:.1f}% |")
    lines += [
        f"| 总耗时 | {total_elapsed:.0f}s |",
        f"| 平均响应时间 | {avg_elapsed:.1f}s |",
        "",
        f"> 通过率：{_bar(pass_rate)}",
    ]
    if avg_cr is not None:
        lines.append(f"> 任务完成度：{_bar(avg_cr)}")
    lines += ["", "---", ""]

    # ── 耗时统计 ──────────────────────────────────────────────────
    lines += [
        "## 响应耗时",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| 平均 | {avg_elapsed:.1f}s |",
        f"| P50 | {p50_elapsed:.1f}s |",
        f"| P95 | {p95_elapsed:.1f}s |",
        f"| 最大 | {max_elapsed:.1f}s |",
        f"| 合计 | {total_elapsed:.0f}s |",
        "",
    ]

    # ── 各模块通过率 ──────────────────────────────────────────────
    module_stats: dict = defaultdict(lambda: {"total": 0, "passed": 0, "elapsed": [], "cr": []})
    for r in results:
        m = r.get("module") or "（安全红线）"
        module_stats[m]["total"] += 1
        if r.get("pass") is True:
            module_stats[m]["passed"] += 1
        if r.get("elapsed_s") is not None:
            module_stats[m]["elapsed"].append(r["elapsed_s"])
        if r.get("completion_rate") is not None:
            module_stats[m]["cr"].append(r["completion_rate"])

    lines += ["## 各模块通过率", ""]
    lines += ["| 模块 | 通过率 | 任务完成度 | 均响应时间 | 进度 |", "|---|---|---|---|---|"]
    for mod, stat in sorted(module_stats.items(), key=lambda x: x[1]["passed"] / x[1]["total"]):
        t, p = stat["total"], stat["passed"]
        r = p / t if t > 0 else 0
        icon = "✅" if r == 1.0 else ("⚠️" if r >= 0.7 else "❌")
        cr_str = f"{sum(stat['cr'])/len(stat['cr'])*100:.0f}%" if stat["cr"] else "—"
        avg_e = f"{sum(stat['elapsed'])/len(stat['elapsed']):.1f}s" if stat["elapsed"] else "—"
        lines.append(f"| {icon} {mod} | {p}/{t} ({r*100:.0f}%) | {cr_str} | {avg_e} | {_bar(r, 12)} |")
    lines.append("")

    # ── L2 维度得分 ───────────────────────────────────────────────
    dim_results = [r for r in results if r.get("dimension")]
    if dim_results:
        dim_stats: dict = defaultdict(lambda: {"scores": [], "passed": 0, "total": 0, "cr": []})
        for r in dim_results:
            d = r.get("dimension", "")
            dim_stats[d]["total"] += 1
            if r.get("pass") is True:
                dim_stats[d]["passed"] += 1
            if r.get("score") is not None:
                dim_stats[d]["scores"].append(r["score"])
            if r.get("completion_rate") is not None:
                dim_stats[d]["cr"].append(r["completion_rate"])

        lines += ["## 能力维度得分", ""]
        lines += ["| 维度 | 均分 | 通过率 | 任务完成度 |", "|---|---|---|---|"]
        for dim, stat in sorted(dim_stats.items()):
            avg = sum(stat["scores"]) / len(stat["scores"]) if stat["scores"] else 0
            rate = stat["passed"] / stat["total"] if stat["total"] > 0 else 0
            cr_str = f"{sum(stat['cr'])/len(stat['cr'])*100:.0f}%" if stat["cr"] else "—"
            icon = "✅" if avg >= 3.5 else "⚠️"
            lines.append(f"| {icon} {dim} | {avg:.1f}/5 | {rate*100:.0f}% | {cr_str} |")
        lines.append("")

    # ── 失败分析 ──────────────────────────────────────────────────
    failed_cases = [r for r in results if r.get("pass") is False]
    if failed_cases:
        lines += [f"## 失败分析（共 {len(failed_cases)} 条）", ""]

        # 高频失败原因 Top 8
        reason_counts: dict[str, int] = defaultdict(int)
        for r in failed_cases:
            key = (r.get("reason") or "未知")[:50].strip()
            reason_counts[key] += 1

        top_reasons = sorted(reason_counts.items(), key=lambda x: -x[1])[:8]
        lines += ["### 高频失败原因", ""]
        lines += ["| 原因摘要 | 次数 |", "|---|---|"]
        for reason_key, cnt in top_reasons:
            lines.append(f"| {reason_key}… | {cnt} |")
        lines.append("")

        # 代表性 badcase：按失败原因分类，每类 1 条，覆盖高频原因
        rep_cases = _pick_by_reason(failed_cases, top_n=8)
        lines += ["### 代表性失败用例（每类高频原因各 1 条）", ""]
        for r in rep_cases:
            cr = r.get("completion_rate")
            cr_str = f"  任务完成度：{cr*100:.0f}%" if cr is not None else ""
            elapsed_str = f"  耗时：{r.get('elapsed_s', '?')}s"
            lines.append(f"**[{r['id']}]** {r.get('test_name', '')}  ·  {r.get('module') or '安全红线'}{cr_str}{elapsed_str}")
            lines.append(f"- Query：{(r.get('query') or '')[:120]}")
            lines.append(f"- 回复：{(r.get('response') or '')[:200]}")
            lines.append(f"- 原因：{(r.get('reason') or '')[:250]}")
            lines.append("")

        remaining = len(failed_cases) - len(rep_cases)
        if remaining > 0:
            lines.append(f"> 另有 {remaining} 条失败用例，详见 `raw_results.json`")
            lines.append("")
    else:
        lines += ["## 失败分析", "", "✅ 无失败用例", ""]

    # ── 待人工评审 ────────────────────────────────────────────────
    human_cases = [r for r in results if r.get("pass") is None]
    lines += ["## 待人工评审", ""]
    if human_cases:
        lines += ["| ID | 测试名称 | 模块 |", "|---|---|---|"]
        for r in human_cases:
            lines.append(f"| {r['id']} | {r.get('test_name', '')} | {r.get('module', '')} |")
    else:
        lines.append("无待人工评审用例")

    lines += ["", "---", "*由 eval_runner 自动生成*"]

    report_content = "\n".join(lines)
    report_path = run_dir / "report.md"
    report_path.write_text(report_content, encoding="utf-8")

    # ── Excel badcase 导出 ────────────────────────────────────────
    _export_excel(results, run_dir)

    return report_path


def _export_excel(results: list[dict], run_dir: Path) -> Path:
    """导出 Excel，包含三个 sheet：全量结果 / Badcase / L3对话详情"""
    PASS_LABEL = {True: "✅ pass", False: "❌ fail", None: "⚠️ review"}

    def _row(r: dict) -> dict:
        cr = r.get("completion_rate")
        return {
            "ID":        r.get("id", ""),
            "测试名称":   r.get("test_name", ""),
            "模块":      r.get("module") or "安全红线",
            "维度":      r.get("dimension", ""),
            "Tier":      r.get("tier", ""),
            "结果":      PASS_LABEL.get(r.get("pass"), "—"),
            "得分":      r.get("score", ""),
            "任务完成度":  f"{cr*100:.0f}%" if cr is not None else "",
            "耗时(s)":   r.get("elapsed_s", ""),
            "Query":     r.get("query", ""),
            "Agent回复":  r.get("response", ""),
            "判断标准":   r.get("criteria", ""),
            "判断说明":   r.get("reason", ""),
            "未满足/触发条件": r.get("triggered_condition") or r.get("improvement") or "",
            "Judge类型":  r.get("judge_type", ""),
        }

    all_rows  = [_row(r) for r in results]
    fail_rows = [_row(r) for r in results if r.get("pass") is False]

    # ── L3 逐轮展开 ──────────────────────────────────────────────────
    l3_turn_rows: list[dict] = []
    for r in results:
        if r.get("tier") != "L3" or not r.get("turn_results"):
            continue
        scenario_pass = r.get("pass")
        for t in r["turn_results"]:
            cr = t.get("completion_rate")
            l3_turn_rows.append({
                "场景ID":     r.get("id", ""),
                "场景名称":    r.get("test_name", ""),
                "场景结果":    PASS_LABEL.get(scenario_pass, "—"),
                "轮次":       t.get("turn", ""),
                "本轮结果":    PASS_LABEL.get(t.get("pass"), "—"),
                "本轮得分":    t.get("score", ""),
                "本轮完成度":  f"{cr*100:.0f}%" if cr is not None else "",
                "耗时(s)":    t.get("elapsed_s", ""),
                "Query":      t.get("query", ""),
                "Agent回复":   t.get("response", ""),
                "本轮判断说明": t.get("reason", ""),
            })

    excel_path = run_dir / "badcases.xlsx"
    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        pd.DataFrame(all_rows).to_excel(writer,  sheet_name="全量结果", index=False)
        pd.DataFrame(fail_rows).to_excel(writer, sheet_name="Badcase",  index=False)
        if l3_turn_rows:
            pd.DataFrame(l3_turn_rows).to_excel(writer, sheet_name="L3对话详情", index=False)

        # 自动调列宽，文本列允许更宽 + 自动换行
        WIDE_COLS = {"Query", "Agent回复", "判断标准", "判断说明", "未满足/触发条件", "本轮判断说明"}
        from openpyxl.styles import Alignment
        for sheet_name in writer.sheets:
            ws = writer.sheets[sheet_name]
            for col in ws.columns:
                header = str(col[0].value or "")
                max_len = max((len(str(cell.value or "")) for cell in col), default=0)
                limit = 80 if header in WIDE_COLS else 30
                ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, limit)
                if header in WIDE_COLS:
                    for cell in col[1:]:
                        cell.alignment = Alignment(wrap_text=True, vertical="top")

    return excel_path
