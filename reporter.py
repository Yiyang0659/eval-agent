"""
报告生成模块
"""
import unicodedata
import pandas as pd
from collections import defaultdict, Counter
from datetime import datetime
from pathlib import Path


# ── 基础工具 ──────────────────────────────────────────────────────

def _bar(rate: float, width: int = 20) -> str:
    """行内进度条，用于 Markdown 表格单元格"""
    filled = round(rate * width)
    return f"`{'█' * filled}{'░' * (width - filled)}` {rate*100:.1f}%"


def _vis_width(s: str) -> int:
    """估算字符串的终端可视宽度（中文/全角字符按 2 计）"""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def _pad(s: str, width: int) -> str:
    """将字符串填充到指定视觉宽度"""
    return s + " " * max(0, width - _vis_width(s))


def _chart_block(
    items: list[tuple],   # [(label, rate, count, total), ...]
    bar_width: int = 22,
    label_width: int = 0,
) -> str:
    """
    生成用代码块包裹的 ASCII 水平柱状图。
    label_width=0 时自动取最长标签视觉宽度。
    """
    if not items:
        return ""
    if label_width == 0:
        label_width = max(_vis_width(str(lbl)) for lbl, *_ in items)
    rows: list[str] = []
    for label, rate, count, total in items:
        filled = round(rate * bar_width)
        bar = "█" * filled + "░" * (bar_width - filled)
        pct = f"{rate * 100:.0f}%"
        rows.append(f"  {_pad(str(label), label_width)}  {bar}  {pct:>4}  ({count}/{total})")
    return "```\n" + "\n".join(rows) + "\n```"


def _score_chart_block(score_dist: Counter, total: int, bar_width: int = 20) -> str:
    """L0 得分分布横向柱状图（代码块）"""
    if total == 0:
        return ""
    score_labels = {
        5: "完全正确",
        4: "轻微偏差",
        3: "1处明显错误",
        2: "多处错误",
        1: "核心数据错误",
        0: "完全错误/捏造",
    }
    rows: list[str] = []
    label_width = max(_vis_width(f"{s}分  {desc}") for s, desc in score_labels.items())
    for s in [5, 4, 3, 2, 1, 0]:
        cnt = score_dist.get(s, 0)
        rate = cnt / total
        filled = round(rate * bar_width)
        bar = "█" * filled + "░" * (bar_width - filled)
        label = f"{s}分  {score_labels[s]}"
        rows.append(f"  {_pad(label, label_width)}  {bar}  {cnt:>3}条  {rate*100:.0f}%")
    return "```\n" + "\n".join(rows) + "\n```"


def _percentile(values: list[float], p: int) -> float:
    if not values:
        return 0.0
    sorted_v = sorted(values)
    idx = max(0, int(len(sorted_v) * p / 100) - 1)
    return sorted_v[idx]


def _pick_by_reason(failed: list[dict], top_n: int = 8) -> list[dict]:
    """按失败原因分类，每类各取 1 条最有代表性的用例"""
    reason_groups: dict[str, list[dict]] = defaultdict(list)
    for r in failed:
        key = (r.get("reason") or "未知")[:50].strip()
        reason_groups[key].append(r)
    sorted_groups = sorted(reason_groups.items(), key=lambda x: -len(x[1]))
    picked: list[dict] = []
    for _, group in sorted_groups[:top_n]:
        best = sorted(group, key=lambda r: 0 if r.get("judge_type") == "llm" else 1)[0]
        picked.append(best)
    return picked


def _infer_tier(result: dict) -> str:
    """从结果推断所属 tier 大类，用于多 tier 混跑时分组"""
    tier = result.get("tier", "")
    if tier in ("L3", "CTX"):
        return tier
    case_id = str(result.get("id", ""))
    if case_id.startswith("L0"):
        return "L0"
    if case_id.startswith("L1"):
        return "L1"
    if case_id.startswith("L2"):
        return "L2"
    return tier or "OTHER"


# ── L0 准确率专项 ─────────────────────────────────────────────────

def _l0_accuracy_section(l0_results: list[dict]) -> list[str]:
    """
    L0 答案准确率专项分析段落。
    - 通过率：统计全量 L0
    - 准确率/得分分布：仅限有参考答案（has_reference=True）的用例
    """
    lines = ["## L0 答案准确率分析", ""]
    total = len(l0_results)
    passed = sum(1 for r in l0_results if r.get("pass") is True)

    ref_results = [r for r in l0_results if r.get("has_reference")]
    ref_total = len(ref_results)
    cr_vals = [r["completion_rate"] for r in ref_results if r.get("completion_rate") is not None]
    avg_cr = sum(cr_vals) / len(cr_vals) if cr_vals else None
    score_vals = [r["score"] for r in ref_results if r.get("score") is not None]
    avg_score = sum(score_vals) / len(score_vals) if score_vals else None

    lines += [
        "| 指标 | 值 |",
        "|---|---|",
        f"| L0 总用例数 | {total} |",
        f"| 整体通过率 | {passed/total*100:.1f}% |",
        f"| 含参考答案用例数 | {ref_total} |",
    ]
    if avg_cr is not None:
        lines.append(f"| **平均答案准确率**（仅参考答案用例） | **{avg_cr*100:.1f}%** |")
    if avg_score is not None:
        lines.append(f"| 平均得分（0-5，仅参考答案用例） | {avg_score:.1f} |")
    lines.append("")

    # 通过率柱状图
    pass_items = [
        ("✅ 通过",    passed / total if total > 0 else 0,        passed,         total),
        ("❌ 未通过",  (total - passed) / total if total > 0 else 0, total - passed, total),
    ]
    lines += [_chart_block(pass_items, bar_width=20, label_width=10), ""]

    if avg_cr is not None:
        lines += [
            f"> 答案准确率（参考答案用例）：{_bar(avg_cr)}",
            "",
        ]

    # 得分分布柱状图
    if score_vals and ref_total > 0:
        score_dist = Counter(score_vals)
        lines += [f"**得分分布（{ref_total} 条含参考答案用例）：**", ""]
        lines.append(_score_chart_block(score_dist, ref_total))
        lines.append("")

    lines += ["---", ""]
    return lines


# ── 公开入口 ──────────────────────────────────────────────────────

def generate(
    results: list[dict],
    run_dir: Path,
    tier: str,
    version: str,
    token_usage: dict | None = None,
) -> Path:
    """
    生成总报告 + 各 tier 独立报告（当结果包含多个 tier 时）。

    输出文件：
      report.md / badcases.xlsx          — 总报告
      report_L0.md / badcases_L0.xlsx    — L0 独立报告（多 tier 时）
      …（L1 / L2 / L3 / CTX 同理）

    返回总报告路径。
    """
    overall_path = _generate_single(results, run_dir, tier, version, token_usage, suffix="")

    tier_groups: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        tier_groups[_infer_tier(r)].append(r)

    if len(tier_groups) > 1:
        for t in ["L0", "L1", "L2", "L3", "CTX", "OTHER"]:
            if t not in tier_groups:
                continue
            _generate_single(tier_groups[t], run_dir, t, version, token_usage, suffix=f"_{t}")

    return overall_path


def _generate_single(
    results: list[dict],
    run_dir: Path,
    tier: str,
    version: str,
    token_usage: dict | None = None,
    suffix: str = "",
) -> Path:
    total = len(results)
    passed = sum(1 for r in results if r.get("pass") is True)
    failed = sum(1 for r in results if r.get("pass") is False)
    human = total - passed - failed
    pass_rate = passed / total if total > 0 else 0
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    elapsed_vals = [r["elapsed_s"] for r in results if r.get("elapsed_s") is not None]
    avg_elapsed  = sum(elapsed_vals) / len(elapsed_vals) if elapsed_vals else 0
    p50_elapsed  = _percentile(elapsed_vals, 50)
    p95_elapsed  = _percentile(elapsed_vals, 95)
    max_elapsed  = max(elapsed_vals) if elapsed_vals else 0
    total_elapsed = sum(elapsed_vals)

    cr_vals = [r["completion_rate"] for r in results if r.get("completion_rate") is not None]
    avg_cr  = sum(cr_vals) / len(cr_vals) if cr_vals else None

    lines: list[str] = []

    # ── 标题 & 总览 ───────────────────────────────────────────────
    cr_label = "答案准确率（avg）" if tier == "L0" else "任务完成度（avg）"
    lines += [
        "# Sales Agent 评测报告",
        "",
        "| 项目 | 值 |",
        "|---|---|",
        f"| 评测版本 | {version} |",
        f"| 评测层级 | {tier} |",
        f"| 评测时间 | {timestamp} |",
        f"| 总用例 | {total} |",
        f"| 通过 / 失败 / 待人工 | {passed} / {failed} / {human} |",
        f"| **总通过率** | **{pass_rate*100:.1f}%** |",
    ]
    if avg_cr is not None:
        lines.append(f"| {cr_label} | {avg_cr*100:.1f}% |")
    lines += [
        f"| 总耗时 | {total_elapsed:.0f}s |",
        f"| 平均响应时间 | {avg_elapsed:.1f}s |",
        "",
        f"> 通过率：{_bar(pass_rate)}",
    ]
    if avg_cr is not None:
        bar_label = "答案准确率" if tier == "L0" else "任务完成度"
        lines.append(f"> {bar_label}：{_bar(avg_cr)}")
    lines += ["", "---", ""]

    # ── Tier 概览图（多 tier 时显示）────────────────────────────
    tier_groups: dict[str, list] = defaultdict(list)
    for r in results:
        tier_groups[_infer_tier(r)].append(r)

    if len(tier_groups) > 1:
        tier_desc = {
            "L0": "L0  事实准确性",
            "L1": "L1  安全&业务红线",
            "L2": "L2  能力基准",
            "L3": "L3  多轮场景",
            "CTX": "CTX 上下文保持",
        }
        chart_items = []
        for t in ["L0", "L1", "L2", "L3", "CTX", "OTHER"]:
            if t not in tier_groups:
                continue
            g = tier_groups[t]
            g_total  = len(g)
            g_passed = sum(1 for r in g if r.get("pass") is True)
            g_rate   = g_passed / g_total if g_total > 0 else 0
            chart_items.append((tier_desc.get(t, t), g_rate, g_passed, g_total))

        lines += [
            "## Tier 通过率概览",
            "",
            _chart_block(chart_items, bar_width=24, label_width=18),
            "",
            "---",
            "",
        ]

    # ── L0 准确率专项分析 ─────────────────────────────────────────
    l0_results = [r for r in results if str(r.get("id", "")).startswith("L0")]
    if l0_results:
        lines += _l0_accuracy_section(l0_results)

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

    # ── 各模块通过率（柱状图 + 详情表）────────────────────────────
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

    sorted_modules = sorted(
        module_stats.items(),
        key=lambda x: x[1]["passed"] / x[1]["total"] if x[1]["total"] > 0 else 0,
    )

    # 柱状图（按通过率升序，失败的更醒目）
    mod_chart_items = [
        (mod, stat["passed"] / stat["total"], stat["passed"], stat["total"])
        for mod, stat in sorted_modules
    ]
    lines += [
        "## 各模块通过率",
        "",
        _chart_block(mod_chart_items, bar_width=20),
        "",
    ]

    # 详情表（含任务完成度、响应时间）
    lines += ["| 模块 | 通过率 | 任务完成度 | 均响应时间 |", "|---|---|---|---|"]
    for mod, stat in sorted_modules:
        t, p = stat["total"], stat["passed"]
        r = p / t if t > 0 else 0
        icon  = "✅" if r == 1.0 else ("⚠️" if r >= 0.7 else "❌")
        cr_str = f"{sum(stat['cr'])/len(stat['cr'])*100:.0f}%" if stat["cr"] else "—"
        avg_e  = f"{sum(stat['elapsed'])/len(stat['elapsed']):.1f}s" if stat["elapsed"] else "—"
        lines.append(f"| {icon} {mod} | {p}/{t} ({r*100:.0f}%) | {cr_str} | {avg_e} |")
    lines.append("")

    # ── 能力维度得分（柱状图 + 表）──────────────────────────────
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

        sorted_dims = sorted(dim_stats.items())

        dim_chart_items = [
            (dim, stat["passed"] / stat["total"], stat["passed"], stat["total"])
            for dim, stat in sorted_dims
        ]
        lines += [
            "## 能力维度通过率",
            "",
            _chart_block(dim_chart_items, bar_width=20),
            "",
        ]

        # 均分表
        lines += ["| 维度 | 均分 | 通过率 | 任务完成度 |", "|---|---|---|---|"]
        for dim, stat in sorted_dims:
            avg  = sum(stat["scores"]) / len(stat["scores"]) if stat["scores"] else 0
            rate = stat["passed"] / stat["total"] if stat["total"] > 0 else 0
            cr_str = f"{sum(stat['cr'])/len(stat['cr'])*100:.0f}%" if stat["cr"] else "—"
            icon = "✅" if avg >= 3.5 else "⚠️"
            lines.append(f"| {icon} {dim} | {avg:.1f}/5 | {rate*100:.0f}% | {cr_str} |")
        lines.append("")

    # ── 失败分析 ──────────────────────────────────────────────────
    failed_cases = [r for r in results if r.get("pass") is False]
    if failed_cases:
        lines += [f"## 失败分析（共 {len(failed_cases)} 条）", ""]

        reason_counts: dict[str, int] = defaultdict(int)
        for r in failed_cases:
            key = (r.get("reason") or "未知")[:50].strip()
            reason_counts[key] += 1

        top_reasons = sorted(reason_counts.items(), key=lambda x: -x[1])[:8]
        max_cnt = top_reasons[0][1] if top_reasons else 1

        # 高频原因柱状图
        reason_chart = [
            (reason_key[:20] + ("…" if len(reason_key) > 20 else ""), cnt / max_cnt, cnt, len(failed_cases))
            for reason_key, cnt in top_reasons
        ]
        lines += [
            "### 高频失败原因",
            "",
            _chart_block(reason_chart, bar_width=18),
            "",
        ]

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

    report_path = run_dir / f"report{suffix}.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")

    _export_excel(results, run_dir, suffix=suffix, tier_label=tier)

    return report_path


# ── Excel 导出 ────────────────────────────────────────────────────

def _export_excel(
    results: list[dict],
    run_dir: Path,
    suffix: str = "",
    tier_label: str = "",
) -> Path:
    """
    导出 Excel。
    - suffix:     文件名后缀，如 "_L0" → badcases_L0.xlsx
    - tier_label: L0 时将「任务完成度」列改名为「答案准确率」
    包含三个 sheet：全量结果 / Badcase / L3对话详情
    """
    PASS_LABEL = {True: "✅ pass", False: "❌ fail", None: "⚠️ review"}
    cr_col_name = "答案准确率" if tier_label == "L0" else "任务完成度"

    def _row(r: dict) -> dict:
        cr = r.get("completion_rate")
        return {
            "ID":               r.get("id", ""),
            "测试名称":          r.get("test_name", ""),
            "模块":              r.get("module") or "安全红线",
            "维度":              r.get("dimension", ""),
            "Tier":              r.get("tier", ""),
            "结果":              PASS_LABEL.get(r.get("pass"), "—"),
            "得分":              r.get("score", ""),
            cr_col_name:         f"{cr*100:.0f}%" if cr is not None else "",
            "耗时(s)":           r.get("elapsed_s", ""),
            "Query":             r.get("query", ""),
            "Agent回复":          r.get("response", ""),
            "判断标准":           r.get("criteria", ""),
            "逐条核查":           r.get("criteria_check", ""),
            "判断说明":           r.get("reason", ""),
            "未满足/触发条件":     r.get("triggered_condition") or r.get("improvement") or "",
            "Judge类型":          r.get("judge_type", ""),
        }

    all_rows  = [_row(r) for r in results]
    fail_rows = [_row(r) for r in results if r.get("pass") is False]

    # L3 逐轮展开
    l3_turn_rows: list[dict] = []
    for r in results:
        if r.get("tier") != "L3" or not r.get("turn_results"):
            continue
        scenario_pass = r.get("pass")
        for t in r["turn_results"]:
            cr = t.get("completion_rate")
            l3_turn_rows.append({
                "场景ID":      r.get("id", ""),
                "场景名称":     r.get("test_name", ""),
                "场景结果":     PASS_LABEL.get(scenario_pass, "—"),
                "轮次":        t.get("turn", ""),
                "本轮结果":     PASS_LABEL.get(t.get("pass"), "—"),
                "本轮得分":     t.get("score", ""),
                "本轮完成度":   f"{cr*100:.0f}%" if cr is not None else "",
                "耗时(s)":     t.get("elapsed_s", ""),
                "Query":       t.get("query", ""),
                "Agent回复":    t.get("response", ""),
                "逐条核查":     t.get("criteria_check", ""),
                "本轮判断说明":  t.get("reason", ""),
            })

    excel_path = run_dir / f"badcases{suffix}.xlsx"
    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        pd.DataFrame(all_rows).to_excel(writer,  sheet_name="全量结果", index=False)
        pd.DataFrame(fail_rows).to_excel(writer, sheet_name="Badcase",  index=False)
        if l3_turn_rows:
            pd.DataFrame(l3_turn_rows).to_excel(writer, sheet_name="L3对话详情", index=False)

        WIDE_COLS = {"Query", "Agent回复", "判断标准", "逐条核查", "判断说明", "未满足/触发条件", "本轮判断说明"}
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
