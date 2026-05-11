"""
从 CSV 批量读取请求，调用 Agent，并将结果写回新的 CSV。
"""
from __future__ import annotations

import asyncio
import csv
from datetime import datetime
from pathlib import Path

import typer
from rich.console import Console

from agent_ws_client import AgentWebSocketClient


app = typer.Typer(help="从 CSV 批量调用 Agent，并保存结果到 CSV")
console = Console()
RESULTS_DIR = Path(__file__).parent / "results"
QUERY_COLUMN_CANDIDATES = ("query", "message", "prompt", "input", "request")


def _resolve_query_column(fieldnames: list[str], query_column: str | None) -> str:
    if query_column:
        if query_column not in fieldnames:
            raise typer.BadParameter(f"CSV 中不存在列：{query_column}")
        return query_column

    for candidate in QUERY_COLUMN_CANDIDATES:
        if candidate in fieldnames:
            return candidate

    raise typer.BadParameter(
        "未找到请求列，请显式传入 --query-column。支持的默认列名："
        + ", ".join(QUERY_COLUMN_CANDIDATES)
    )


def _load_csv_rows(csv_path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
        fieldnames = list(reader.fieldnames or [])

    if not fieldnames:
        raise typer.BadParameter("CSV 表头为空，无法读取。")

    return fieldnames, rows


def _build_output_path(input_csv: Path, output_csv: Path | None) -> Path:
    if output_csv is not None:
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        return output_csv

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    return RESULTS_DIR / f"{timestamp}_{input_csv.stem}_results.csv"


def _write_csv_rows(
    output_csv: Path,
    fieldnames: list[str],
    rows: list[dict[str, str]],
) -> None:
    with output_csv.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


async def _run_csv_batch(
    input_csv: Path,
    output_csv: Path,
    query_column: str | None,
    retries: int,
    limit: int,
) -> Path:
    fieldnames, rows = _load_csv_rows(input_csv)
    resolved_query_column = _resolve_query_column(fieldnames, query_column)

    if limit > 0:
        rows = rows[:limit]

    extra_columns = [
        "response",
        "elapsed_s",
        "status",
        "started_at",
        "finished_at",
    ]
    output_fieldnames = fieldnames + [
        column for column in extra_columns if column not in fieldnames
    ]

    processed_rows: list[dict[str, str]] = []

    async with AgentWebSocketClient() as client:
        total = len(rows)
        for index, row in enumerate(rows, 1):
            row_data = dict(row)
            query = (row_data.get(resolved_query_column) or "").strip()
            started_at = datetime.now()

            if not query:
                row_data["response"] = ""
                row_data["elapsed_s"] = "0.00"
                row_data["status"] = "skipped"
                row_data["started_at"] = started_at.isoformat(timespec="milliseconds")
                row_data["finished_at"] = datetime.now().isoformat(timespec="milliseconds")
                processed_rows.append(row_data)
                _write_csv_rows(output_csv, output_fieldnames, processed_rows)
                console.print(
                    f"[yellow][{index}/{total}] 跳过：{resolved_query_column} 为空[/yellow]"
                )
                continue

            console.print(f"[dim][{index}/{total}] 请求中[/dim] {query[:60]}")

            response, elapsed = await client.ask(query, retries=retries)
            finished_at = datetime.now()

            row_data["response"] = response
            row_data["elapsed_s"] = f"{elapsed:.2f}"
            row_data["status"] = "error" if response.startswith("[AGENT_ERROR]") else "ok"
            row_data["started_at"] = started_at.isoformat(timespec="milliseconds")
            row_data["finished_at"] = finished_at.isoformat(timespec="milliseconds")
            processed_rows.append(row_data)

            _write_csv_rows(output_csv, output_fieldnames, processed_rows)

            status_color = "red" if row_data["status"] == "error" else "green"
            console.print(
                f"[{status_color}][{index}/{total}] {row_data['status']}[/"
                f"{status_color}] [dim]{elapsed:.1f}s[/dim]"
            )

    return output_csv


@app.command()
def run(
    input_csv: Path = typer.Argument(..., exists=True, dir_okay=False, help="输入 CSV 文件"),
    output_csv: Path = typer.Option(None, "--output", "-o", help="输出 CSV 文件路径"),
    query_column: str = typer.Option(None, "--query-column", help="请求内容所在列名"),
    retries: int = typer.Option(3, "--retries", min=1, help="单条请求重试次数"),
    limit: int = typer.Option(0, "--limit", min=0, help="只处理前 N 行，0 表示全量"),
):
    """
    从 CSV 读取请求列，逐条调用 Agent，并写回结果。
    """
    target_output = _build_output_path(input_csv, output_csv)
    console.print(f"[cyan]输入文件：{input_csv}[/cyan]")
    console.print(f"[cyan]输出文件：{target_output}[/cyan]")

    result_path = asyncio.run(
        _run_csv_batch(
            input_csv=input_csv,
            output_csv=target_output,
            query_column=query_column,
            retries=retries,
            limit=limit,
        )
    )

    console.print(f"[green]✓ 处理完成，结果已保存：{result_path}[/green]")


if __name__ == "__main__":
    app()
