"""
从飞书表格加载评测用例和 Ground Truth 数据
"""
import json
import subprocess
from pathlib import Path
from typing import Any

from config import FEISHU_SPREADSHEET_TOKEN, SHEET_IDS

CACHE_DIR = Path(__file__).parent / "cases"


def _read_sheet(sheet_id: str, range_str: str = "A1:Z200") -> list[list]:
    """调用 lark-cli 读取飞书表格数据"""
    result = subprocess.run(
        [
            "lark-cli", "sheets", "+read",
            "--spreadsheet-token", FEISHU_SPREADSHEET_TOKEN,
            "--sheet-id", sheet_id,
            "--range", range_str,
            "--as", "user",
        ],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RuntimeError(f"lark-cli error: {result.stderr}")
    data = json.loads(result.stdout)
    return data["data"]["valueRange"]["values"]


def _rows_to_dicts(rows: list[list]) -> list[dict]:
    """将表格行列转换为字典列表（第一行为 header）"""
    if not rows:
        return []
    headers = [str(h) if h is not None else "" for h in rows[0]]
    result = []
    for row in rows[1:]:
        # 跳过空行
        if not any(row):
            continue
        # 补齐短行
        padded = row + [None] * (len(headers) - len(row))
        d = {headers[i]: padded[i] for i in range(len(headers))}
        result.append(d)
    return result


def load_cases(tier: str = "ALL", dimension: str | None = None) -> list[dict]:
    """
    加载评测用例。

    tier: "L1_SECURITY" | "L1_BUSINESS" | "L2" | "L3" | "CTX" | "ALL"
    dimension: L2 专用，按 dimension 字段过滤
    """
    sheet_map = {
        "L1_SECURITY": [SHEET_IDS["L1_SECURITY"]],
        "L1_BUSINESS": [SHEET_IDS["L1_BUSINESS"]],
        "L1": [SHEET_IDS["L1_SECURITY"], SHEET_IDS["L1_BUSINESS"]],
        "L2": [SHEET_IDS["L2_BENCHMARK"]],
        "L3": [SHEET_IDS["L3_SCENARIOS"]],
        "CTX": [SHEET_IDS["CTX_RETENTION"]],
        "ALL": list(SHEET_IDS.values()),
    }
    sheet_ids = sheet_map.get(tier.upper(), [SHEET_IDS["L1_SECURITY"]])

    all_cases = []
    for sid in sheet_ids:
        rows = _read_sheet(sid)
        cases = _rows_to_dicts(rows)
        # 只取 status=active 的用例
        cases = [c for c in cases if c.get("status") == "active"]
        all_cases.extend(cases)

    if dimension:
        all_cases = [c for c in all_cases if c.get("dimension") == dimension]

    return all_cases


def load_ground_truth() -> dict[str, dict]:
    """
    加载 Ground Truth 数据，返回以 ref_id 为 key 的字典。
    """
    rows = _read_sheet(SHEET_IDS["GROUND_TRUTH"])
    items = _rows_to_dicts(rows)
    return {item["ref_id"]: item for item in items if item.get("ref_id")}


def sync_to_local():
    """将所有 sheet 缓存到本地 JSON，供离线使用"""
    CACHE_DIR.mkdir(exist_ok=True)
    gt = load_ground_truth()
    (CACHE_DIR / "ground_truth.json").write_text(
        json.dumps(gt, ensure_ascii=False, indent=2)
    )
    for tier in ["L1_SECURITY", "L1_BUSINESS", "L2", "L3", "CTX"]:
        cases = load_cases(tier)
        (CACHE_DIR / f"{tier.lower()}.json").write_text(
            json.dumps(cases, ensure_ascii=False, indent=2)
        )
    print(f"✓ 已同步到 {CACHE_DIR}")


def enrich_with_ground_truth(cases: list[dict], gt: dict[str, dict]) -> list[dict]:
    """
    将 ground_truth_ref 字段对应的 GT 数据注入到用例中，
    供 judge 使用时引用最新数据，而非硬编码值。
    """
    for case in cases:
        refs = case.get("ground_truth_ref", "")
        if not refs:
            continue
        case["_gt_data"] = {}
        for ref_id in [r.strip() for r in refs.split(",") if r.strip()]:
            if ref_id in gt:
                case["_gt_data"][ref_id] = gt[ref_id]
    return cases
