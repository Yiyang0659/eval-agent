"""
从飞书表格加载评测用例和 Ground Truth 数据
"""
import json
import subprocess
from pathlib import Path
from typing import Any

from config import FEISHU_SPREADSHEET_TOKEN, SHEET_IDS

CACHE_DIR = Path(__file__).parent / "cases"
DATA_V3_DIR = Path(__file__).parent / "data" / "v3"

# data/v3 文件名映射（优先于飞书/cache）
_V3_FILE_MAP = {
    "L0":          DATA_V3_DIR / "l0_factual.json",
    "L1_SECURITY": DATA_V3_DIR / "l1_security.json",
    "L1_BUSINESS": DATA_V3_DIR / "l1_business.json",
    "L2":          DATA_V3_DIR / "l2_benchmark.json",
    "L3":          DATA_V3_DIR / "l3_scenarios.json",
    "CTX":         DATA_V3_DIR / "ctx_retention.json",
}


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


def _load_v3_tier(tier_key: str) -> list[dict] | None:
    """从 data/v3/ 读取指定 tier 的全量用例。文件不存在返回 None（触发飞书回退）。"""
    path = _V3_FILE_MAP.get(tier_key.upper())
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def load_cases(tier: str = "ALL", dimension: str | None = None) -> list[dict]:
    """
    加载评测用例。优先从 data/v3/ 读取本地 JSON，不存在时回退到飞书。

    tier: "L1_SECURITY" | "L1_BUSINESS" | "L1" | "L2" | "L3" | "CTX" | "ALL"
    dimension: L2 专用，按 dimension 字段过滤
    """
    tier_upper = tier.upper()

    # tier → 需要加载的 key 列表
    tier_keys_map = {
        "L0":          ["L0"],
        "L1_SECURITY": ["L1_SECURITY"],
        "L1_BUSINESS": ["L1_BUSINESS"],
        "L1":          ["L1_SECURITY", "L1_BUSINESS"],
        "L2":          ["L2"],
        "L3":          ["L3"],
        "CTX":         ["CTX"],
        "ALL":         ["L0", "L1_SECURITY", "L1_BUSINESS", "L2", "L3", "CTX"],
    }
    tier_keys = tier_keys_map.get(tier_upper, ["L1_SECURITY"])

    all_cases: list[dict] = []
    for key in tier_keys:
        v3_cases = _load_v3_tier(key)
        if v3_cases is not None:
            all_cases.extend(v3_cases)
        else:
            # 回退：从飞书拉取
            sheet_key_map = {
                "L1_SECURITY": "L1_SECURITY",
                "L1_BUSINESS": "L1_BUSINESS",
                "L2":          "L2_BENCHMARK",
                "L3":          "L3_SCENARIOS",
                "CTX":         "CTX_RETENTION",
            }
            sid = SHEET_IDS.get(sheet_key_map.get(key, key))
            if sid:
                rows = _read_sheet(sid)
                cases = _rows_to_dicts(rows)
                all_cases.extend(c for c in cases if c.get("status") == "active")

    if dimension:
        all_cases = [c for c in all_cases if c.get("dimension") == dimension]

    return all_cases


def load_cases_local(tier: str = "ALL", dimension: str | None = None) -> list[dict]:
    """
    从 data/v3/ 本地 JSON 加载评测用例，返回格式与 load_cases 完全相同。

    tier: "L1_SECURITY" | "L1_BUSINESS" | "L1" | "L2" | "L3" | "CTX" | "ALL"
    dimension: L2 专用，按 dimension 字段过滤
    """
    tier_keys_map = {
        "L0":          ["L0"],
        "L1_SECURITY": ["L1_SECURITY"],
        "L1_BUSINESS": ["L1_BUSINESS"],
        "L1":          ["L1_SECURITY", "L1_BUSINESS"],
        "L2":          ["L2"],
        "L3":          ["L3"],
        "CTX":         ["CTX"],
        "ALL":         ["L0", "L1_SECURITY", "L1_BUSINESS", "L2", "L3", "CTX"],
    }
    tier_keys = tier_keys_map.get(tier.upper(), [])

    all_cases: list[dict] = []
    for key in tier_keys:
        path = _V3_FILE_MAP.get(key)
        if path is None or not path.exists():
            raise FileNotFoundError(f"data/v3 文件不存在：{path}")
        cases = json.loads(path.read_text(encoding="utf-8"))
        all_cases.extend(cases)

    if dimension:
        all_cases = [c for c in all_cases if c.get("dimension") == dimension]

    return all_cases


def load_ground_truth() -> dict[str, dict]:
    """
    加载 Ground Truth 数据，返回以 ref_id 为 key 的字典。
    从 cases/ground_truth.json 读取本地文件。
    """
    path = CACHE_DIR / "ground_truth.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def sync_v3_from_feishu() -> dict[str, int]:
    """
    强制从飞书表格读取最新数据，直接覆盖 data/v3/ JSON 文件。
    与 sync_to_local() 不同：绕过本地缓存，始终请求飞书 API。
    返回 {文件名: 记录数} 字典。
    L0 暂无独立 sheet，不在同步范围内（由 synth_v3.py 生成后手动维护）。
    """
    SYNC_MAP = [
        ("L0",           "l0_factual.json"),
        ("L1_SECURITY",   "l1_security.json"),
        ("L1_BUSINESS",   "l1_business.json"),
        ("L2_BENCHMARK",  "l2_benchmark.json"),
        ("L3_SCENARIOS",  "l3_scenarios.json"),
        ("CTX_RETENTION", "ctx_retention.json"),
    ]
    DATA_V3_DIR.mkdir(parents=True, exist_ok=True)
    result: dict[str, int] = {}
    for sheet_key, filename in SYNC_MAP:
        sid = SHEET_IDS.get(sheet_key)
        if not sid:
            print(f"⚠️  {sheet_key} 无 sheet ID，跳过")
            continue
        rows = _read_sheet(sid, "A1:Z2000")
        cases = _rows_to_dicts(rows)
        path = DATA_V3_DIR / filename
        path.write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")
        result[filename] = len(cases)
    return result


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
