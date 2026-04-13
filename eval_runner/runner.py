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


if __name__ == "__main__":
    app()
