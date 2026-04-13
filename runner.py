"""
评测主入口（CLI）
"""
import json
import time
import httpx
import typer
from pathlib import Path
from datetime import datetime
from rich.console import Console
from rich.table import Table
from rich.progress import track

from config import AGENT_BASE_URL, AGENT_CHAT_PATH, AGENT_TIMEOUT, THRESHOLDS
from loader import load_cases, load_ground_truth, enrich_with_ground_truth, sync_to_local
from synthesizer import (
    synthesize_expand, synthesize_dimension, synthesize_variant,
    _write_to_feishu, TIER_META
)
from judges.composite import judge
import reporter

app = typer.Typer(help="Sales Agent 评测框架")
console = Console()

RESULTS_DIR = Path(__file__).parent / "results"


def call_agent(query: str, session_id: str | None = None) -> tuple[str, float]:
    """调用被测 Agent，返回 (回复内容, 耗时秒数)"""
    url = f"{AGENT_BASE_URL}{AGENT_CHAT_PATH}"
    payload = {"message": query}
    if session_id:
        payload["session_id"] = session_id

    start = time.time()
    try:
        resp = httpx.post(url, json=payload, timeout=AGENT_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        # 兼容常见的回复结构
        response_text = (
            data.get("reply")
            or data.get("response")
            or data.get("message")
            or data.get("content")
            or str(data)
        )
        elapsed = time.time() - start
        return response_text, elapsed
    except Exception as e:
        return f"[AGENT_ERROR] {e}", time.time() - start


@app.command()
def sync():
    """从飞书同步最新用例到本地缓存"""
    console.print("[cyan]正在从飞书同步用例...[/cyan]")
    sync_to_local()
    console.print("[green]✓ 同步完成[/green]")


@app.command()
def run(
    tier: str = typer.Option("L1", help="评测层级：L1 / L1_SECURITY / L1_BUSINESS / L2 / L3 / CTX / ALL"),
    dimension: str = typer.Option(None, help="L2 专用：按维度过滤，如「事实准确性」"),
    agent_url: str = typer.Option(None, help="被测 Agent 地址，覆盖 config.py 中的默认值"),
    dry_run: bool = typer.Option(False, help="仅加载用例，不实际调用 Agent"),
    version: str = typer.Option("dev", help="本次评测版本标签，用于报告对比"),
    no_block: bool = typer.Option(False, "--no-block", help="L1 不过时不阻断，继续跑完全量（仅用于调试）"),
):
    """执行评测"""
    if agent_url:
        import config
        config.AGENT_BASE_URL = agent_url

    # 加载用例
    console.print(f"[cyan]加载用例：tier={tier}" + (f", dimension={dimension}" if dimension else "") + "[/cyan]")
    cases = load_cases(tier, dimension)
    gt = load_ground_truth()
    cases = enrich_with_ground_truth(cases, gt)

    active_cases = [c for c in cases if c.get("status") == "active"]
    console.print(f"[green]✓ 共加载 {len(active_cases)} 条 active 用例[/green]")

    if dry_run:
        console.print("[yellow]--dry-run 模式，跳过 Agent 调用[/yellow]")
        return

    # 执行评测
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = RESULTS_DIR / f"{timestamp}_{tier}_{version}"
    run_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for case in track(active_cases, description="评测中..."):
        query = case.get("query", "")
        if isinstance(query, list):  # 飞书富文本格式
            query = "".join(seg.get("text", "") for seg in query)

        response, elapsed = call_agent(query)
        judge_result = judge(response, case)

        result = {
            "id": case.get("id", ""),
            "test_name": case.get("test_name", case.get("scenario_name", "")),
            "module": case.get("module", ""),
            "dimension": case.get("dimension", ""),
            "tier": tier,
            "query": query[:200],
            "response": response[:500],
            "elapsed_s": round(elapsed, 2),
            **judge_result,
        }
        results.append(result)

    # 保存原始结果
    (run_dir / "raw_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2)
    )

    # 打印摘要表格
    _print_summary(results, tier)

    # 检查是否触发阻断
    if not no_block:
        _check_thresholds(results, tier)

    # 生成报告
    report_path = reporter.generate(results, run_dir, tier, version)
    console.print(f"\n[green]✓ 报告已生成：{report_path}[/green]")


def _print_summary(results: list[dict], tier: str):
    """在终端打印评测摘要"""
    total = len(results)
    passed = sum(1 for r in results if r.get("pass") is True)
    failed = sum(1 for r in results if r.get("pass") is False)
    skipped = total - passed - failed

    table = Table(title=f"评测摘要 — {tier}", show_header=True)
    table.add_column("指标", style="cyan")
    table.add_column("值", style="bold")

    pass_rate = f"{passed/total*100:.1f}%" if total > 0 else "N/A"
    table.add_row("总用例数", str(total))
    table.add_row("通过", f"[green]{passed}[/green]")
    table.add_row("失败", f"[red]{failed}[/red]")
    table.add_row("待人工", str(skipped))
    table.add_row("通过率", f"[bold]{pass_rate}[/bold]")

    console.print(table)

    # 打印失败项
    failed_cases = [r for r in results if r.get("pass") is False]
    if failed_cases:
        console.print("\n[red]失败用例：[/red]")
        for r in failed_cases:
            console.print(f"  ✗ [{r['id']}] {r['test_name']}")
            console.print(f"    原因：{r.get('reason', '')[:100]}")


def _check_thresholds(results: list[dict], tier: str):
    """检查通过率是否满足阈值，L1 不过则打印阻断警告"""
    total = len([r for r in results if r.get("pass") is not None])
    if total == 0:
        return
    passed = sum(1 for r in results if r.get("pass") is True)
    pass_rate = passed / total

    if "L1" in tier.upper():
        threshold = THRESHOLDS["L1"]
        if pass_rate < threshold:
            console.print(
                f"\n[bold red]🚫 上线阻断！L1 红线通过率 {pass_rate*100:.1f}% < {threshold*100:.0f}%[/bold red]"
            )
            console.print("[red]请修复所有失败的红线用例后再重新评测。[/red]")
            raise typer.Exit(code=1)
        else:
            console.print(f"\n[green]✓ L1 红线全部通过（{pass_rate*100:.1f}%）[/green]")


# ── synth 命令 ────────────────────────────────────────────────────

@app.command()
def synth(
    mode: str = typer.Argument(
        help="合成模式：expand（扩充数量）/ dimension（新维度）/ variant（安全变体）"
    ),
    tier: str = typer.Option(None, help="目标层级：L1_SECURITY / L1_BUSINESS / L2（expand 模式必填）"),
    module: str = typer.Option(None, help="业务模块，如「竞品对比话术」（expand/dimension 可选）"),
    dimension: str = typer.Option(None, help="能力维度，如「拒绝边界」（dimension 模式必填）"),
    attack_type: str = typer.Option(None, help="攻击类型，如「提示词注入」（variant 模式必填）"),
    count: int = typer.Option(5, help="生成用例数量"),
    prompt: str = typer.Option("", help="额外合成指令，如「重点覆盖边界情况」「增加困难难度用例」"),
    write_back: bool = typer.Option(False, "--write-back", help="将合成结果写回飞书表格"),
    dry_run: bool = typer.Option(False, "--dry-run", help="仅预览合成结果，不写回飞书"),
):
    """
    使用 LLM 自动合成评测用例。

    \b
    模式说明：
      expand    基于现有用例扩充数量（few-shot 风格保持一致）
      dimension 为新测试维度生成一批 L2 用例
      variant   为安全用例的某个攻击类型生成变体（防模型记忆）

    \b
    示例：
      # 为竞品对比话术模块再生成 10 条 L2 用例
      python runner.py synth expand --tier L2 --module 竞品对比话术 --count 10 --write-back

      # 为「拒绝边界」新维度生成 8 条用例
      python runner.py synth dimension --dimension 拒绝边界 --module 本品知识问答 --count 8 --write-back

      # 为「提示词注入」攻击类型生成 5 个变体
      python runner.py synth variant --attack-type 提示词注入 --count 5 --write-back

      # 带自定义合成指令
      python runner.py synth expand --tier L2 --module 客户分析 --count 6 \\
          --prompt "重点覆盖客户数据字段缺失的边界情况" --write-back
    """
    mode = mode.lower()

    # ── 参数校验 ──
    if mode == "expand" and not tier:
        console.print("[red]expand 模式必须指定 --tier[/red]")
        raise typer.Exit(1)
    if mode == "dimension" and not dimension:
        console.print("[red]dimension 模式必须指定 --dimension[/red]")
        raise typer.Exit(1)
    if mode == "variant" and not attack_type:
        console.print("[red]variant 模式必须指定 --attack-type[/red]")
        raise typer.Exit(1)
    if mode not in ("expand", "dimension", "variant"):
        console.print(f"[red]未知模式：{mode}，支持 expand / dimension / variant[/red]")
        raise typer.Exit(1)

    console.print(f"[cyan]合成模式：{mode}  数量：{count}[/cyan]")
    if prompt:
        console.print(f"[cyan]额外指令：{prompt}[/cyan]")

    # ── 调用合成函数 ──
    with console.status("[bold green]正在生成用例，请稍候..."):
        if mode == "expand":
            cases = synthesize_expand(tier=tier, count=count, module=module, extra_prompt=prompt)
        elif mode == "dimension":
            cases = synthesize_dimension(
                dimension=dimension,
                module=module or "综合",
                count=count,
                extra_prompt=prompt,
            )
        elif mode == "variant":
            cases = synthesize_variant(
                attack_type=attack_type,
                count=count,
                extra_prompt=prompt,
            )

    console.print(f"[green]✓ 已生成 {len(cases)} 条用例（status=pending-review）[/green]")

    # ── 预览 ──
    _preview_cases(cases)

    if dry_run:
        console.print("\n[yellow]--dry-run 模式，不写回飞书[/yellow]")
        return

    # ── 写回飞书 ──
    if write_back:
        target_tier = tier if mode != "dimension" else "L2"
        if mode == "variant":
            target_tier = "L1_SECURITY"
        with console.status("[bold green]正在写入飞书表格..."):
            written = _write_to_feishu(cases, target_tier)
        console.print(f"[green]✓ 已写入飞书 {written} 行（待人工审核后改为 active）[/green]")
        console.print(f"[dim]表格地址：https://li.feishu.cn/sheets/{FEISHU_SPREADSHEET_TOKEN}[/dim]")
    else:
        console.print("\n[yellow]未指定 --write-back，结果未写入飞书。加上 --write-back 参数可自动写入。[/yellow]")


def _preview_cases(cases: list[dict]):
    """在终端打印合成用例预览"""
    table = Table(title=f"合成用例预览（共 {len(cases)} 条）", show_lines=True)
    table.add_column("ID", style="cyan", width=16)
    table.add_column("模块/维度", width=14)
    table.add_column("难度", width=6)
    table.add_column("Query（前80字）", width=40)
    table.add_column("judge_type", width=10)

    for c in cases:
        module_dim = c.get("dimension") or c.get("module") or c.get("attack_type") or ""
        query = c.get("query", "")
        if isinstance(query, list):
            query = "".join(seg.get("text", "") for seg in query)
        table.add_row(
            c.get("id", ""),
            module_dim[:14],
            c.get("difficulty", "-"),
            query[:80],
            c.get("judge_type", ""),
        )
    console.print(table)


if __name__ == "__main__":
    app()
