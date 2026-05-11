"""
评测主入口（CLI）
"""
import asyncio
import json
import re
import threading
import time
import uuid
from collections import defaultdict
import websockets
import typer
from pathlib import Path
from datetime import datetime
from rich.console import Console
from rich.table import Table

from config import (
    AGENT_WS_URL,
    AGENT_AMP_TOKEN,
    AGENT_TIMEOUT,
    FEISHU_SPREADSHEET_TOKEN,
    THRESHOLDS,
)
from loader import load_cases_local, load_ground_truth, enrich_with_ground_truth, sync_to_local, sync_v3_from_feishu
from synthesizer import (
    synthesize_expand, synthesize_dimension, synthesize_variant,
    _write_to_feishu
)
from judges.composite import judge
from judges.llm_judge import get_token_usage, reset_token_usage
import reporter

app = typer.Typer(help="Sales Agent 评测框架")
console = Console()

RESULTS_DIR = Path(__file__).parent / "results"


def _result_tier(case_id: str, cli_tier: str) -> str:
    """从 case ID 前缀推断实际 tier，用于多 tier 混跑时在结果中正确标记"""
    if case_id.startswith("L0"):
        return "L0"
    if case_id.startswith("L1"):
        return "L1"
    if case_id.startswith("L2"):
        return "L2"
    return cli_tier



# ── 持久 WebSocket（整个 run 共享一个连接，避免每次重连触发问候语）────────────
_bg_loop: asyncio.AbstractEventLoop | None = None
_persistent_ws: "websockets.WebSocketClientProtocol | None" = None


def _init_bg_loop() -> None:
    """在后台线程启动一个常驻 asyncio 事件循环。"""
    global _bg_loop
    if _bg_loop is not None and _bg_loop.is_running():
        return
    loop = asyncio.new_event_loop()
    t = threading.Thread(target=loop.run_forever, daemon=True)
    t.start()
    deadline = time.time() + 5
    while not loop.is_running() and time.time() < deadline:
        time.sleep(0.01)
    _bg_loop = loop


def _bg(coro, timeout: float = AGENT_TIMEOUT + 30):
    """在后台事件循环中执行协程，同步等待结果。"""
    assert _bg_loop and _bg_loop.is_running(), "Background event loop not running"
    return asyncio.run_coroutine_threadsafe(coro, _bg_loop).result(timeout=timeout)


def _ws_url() -> str:
    """生成唯一 clientId 的 WebSocket URL。"""
    m = re.match(r'^(wss?://[^/]+/ws/relay/)\d+(/\S*)$', AGENT_WS_URL)
    if m:
        unique_id = uuid.uuid4().int >> 96
        return f"{m.group(1)}{unique_id}{m.group(2)}"
    return AGENT_WS_URL


async def _open_persistent_ws() -> None:
    global _persistent_ws
    url = f"{_ws_url()}?amp-token={AGENT_AMP_TOKEN}"
    _persistent_ws = await websockets.connect(url, compression=None, open_timeout=15)


async def _close_persistent_ws() -> None:
    global _persistent_ws
    if _persistent_ws:
        try:
            if _persistent_ws.state.value == 1:  # OPEN
                await _persistent_ws.close()
        except Exception:
            pass
        _persistent_ws = None


async def _drain_ws(ws) -> None:
    """发送新 query 前，排空 WS 缓冲区中来自上一个 query 的残留消息。"""
    while True:
        try:
            await asyncio.wait_for(ws.recv(), timeout=1.5)
        except asyncio.TimeoutError:
            break


def _looks_intermediate(text: str) -> bool:
    """
    判断 chat:final 内容是否为工具调用中间步骤，而非真正答案。
    中间步骤通常以冒号结尾，或含有工具调用的通知短语。
    """
    stripped = text.strip()
    # 以中/英文冒号结尾，说明正文尚未输出
    if stripped.endswith('：') or stripped.endswith(':'):
        return True
    # 工具调用通知常见模式
    for pattern in (r'让我先读取', r'让我先查', r'先调用', r'正在调用'):
        if re.search(pattern, stripped):
            return True
    return False


async def _send_recv_ws(query: str, ws=None) -> tuple[str, float, bool]:
    """
    通过指定 ws（或全局持久连接）发送消息并等待完整回复。
    返回 (回复文本, 耗时秒数, got_final: bool)。
    got_final=False 表示超时未收到任何 final，调用方应重建连接。

    Agent 有时会发两条 chat:final：
    - 第一条：工具调用中间步骤（"正在调用..."，通常以冒号结尾）
    - 第二条：真正答案
    处理策略：
    - 若第一条 final 内容像是中间步骤，标记 after_intermediate=True，
      继续以满超时等待第二条（不进入宽限期，防止工具运行 20-30s 时提前退出）
    - 收到第二条 final 后立即 break（真正答案已到）
    - 若第一条 final 看起来是真正答案，进入 20s 宽限期防止遗漏罕见第二条
    - 宽限期内若有新 delta 到来（说明还在生成），重置为正常等待
    - 发送前先 drain 掉上一 query 留在缓冲区的残留消息
    """
    if ws is None:
        ws = _persistent_ws
    if ws is None or ws.state.value != 1:  # 1 = OPEN
        return "[AGENT_ERROR] WebSocket 未连接", 0.0, False

    # 发送前清空缓冲区，防止残留消息污染本次接收
    await _drain_ws(ws)

    recv_timeout = max(AGENT_TIMEOUT * 2, 120)
    grace_after_final = 20  # 收到非中间 final 后再等 20s，捕获可能的第二条 final

    start = time.time()
    await ws.send(json.dumps({
        "type": "req",
        "id": str(uuid.uuid4()),
        "method": "chat.send",
        "params": {"message": query},
    }))

    full_text = ""
    got_final = False
    after_intermediate = False  # 已收到一条中间 final，正在等真正答案
    deadline = time.time() + recv_timeout

    while time.time() < deadline:
        if got_final:
            remaining = min(deadline - time.time(), grace_after_final)
        else:
            remaining = deadline - time.time()
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        except asyncio.TimeoutError:
            break

        msg = json.loads(raw)
        event = msg.get("event")
        payload = msg.get("payload", {})

        if event == "agent":
            delta = payload.get("data", {}).get("delta", "")
            if delta:
                full_text += delta
                if got_final:
                    # 收到新 delta 说明 agent 还在生成，重置为正常等待模式
                    got_final = False

        elif event == "chat" and payload.get("state") == "final":
            content = payload.get("message", {}).get("content", [])
            if content:
                full_text = "".join(
                    c.get("text", "") for c in content if c.get("type") == "text"
                )
            if full_text:
                if after_intermediate:
                    # 这是第二条 final（真正答案），立即结束
                    got_final = True
                    break
                elif _looks_intermediate(full_text):
                    # 这是工具调用中间步骤，继续用满超时等真正答案（不进入宽限期）
                    after_intermediate = True
                    got_final = False
                else:
                    # 看起来是真正答案，进入短暂宽限期防止遗漏第二条
                    got_final = True

        elif event == "openclaw.error":
            return f"[AGENT_ERROR] {payload.get('message', 'ws error')}", time.time() - start, False

    return full_text or "[AGENT_ERROR] 无回复", time.time() - start, got_final


# _call_agent_ws：已被 L3/CTX 的持久连接方案取代，保留备用
async def _call_agent_ws(query: str, session_key: str | None = None) -> tuple[str, float, str | None]:
    """L3/CTX 专用：每次独立建连，返回 (回复内容, 耗时秒数, session_key)。"""
    ws_url = f"{_ws_url()}?amp-token={AGENT_AMP_TOKEN}"
    start = time.time()
    try:
        async with websockets.connect(ws_url, compression=None, open_timeout=15) as ws:
            params: dict = {"message": query}
            if session_key:
                params["sessionKey"] = session_key
            await ws.send(json.dumps({
                "type": "req",
                "id": str(uuid.uuid4()),
                "method": "chat.send",
                "params": params,
            }))
            full_text = ""
            new_session_key = session_key
            deadline = time.time() + AGENT_TIMEOUT
            while time.time() < deadline:
                remaining = deadline - time.time()
                raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                msg = json.loads(raw)
                event = msg.get("event")
                payload = msg.get("payload", {})
                if event == "agent":
                    delta = payload.get("data", {}).get("delta", "")
                    if delta:
                        full_text += delta
                    if not new_session_key:
                        new_session_key = payload.get("sessionKey")
                elif event == "chat" and payload.get("state") == "final":
                    content = payload.get("message", {}).get("content", [])
                    if content:
                        full_text = "".join(
                            c.get("text", "") for c in content if c.get("type") == "text"
                        )
                    if not new_session_key:
                        new_session_key = payload.get("sessionKey")
                    if full_text:
                        break
                elif event == "openclaw.error":
                    return f"[AGENT_ERROR] {payload.get('message', 'ws error')}", time.time() - start, None
        return full_text or "[AGENT_ERROR] 无回复", time.time() - start, new_session_key
    except Exception as e:
        return f"[AGENT_ERROR] {e}", time.time() - start, None


def _is_greeting(text: str) -> bool:
    """判断 agent 回复是否为开场问候语（自我介绍）而非实质性答复。"""
    t = text.strip()
    return (
        t.startswith("你好！我是") or
        t.startswith("您好！我是") or
        t.startswith("你好，我是") or
        t.startswith("您好，我是")
    )


def call_agent(query: str, retries: int = 3) -> tuple[str, float]:
    """调用被测 Agent，使用持久 WebSocket（同一会话内无需重连，不触发问候语）。
    - 若收到问候语而非实质答复：自动用原问题重试一次
    - 若超时未收到 chat:final：重建连接（含 warmup）避免污染后续调用"""
    last_reply, last_elapsed = "", 0.0
    for attempt in range(1, retries + 1):
        try:
            reply, elapsed, got_final = _bg(_send_recv_ws(query))
        except Exception as e:
            reply, elapsed, got_final = f"[AGENT_ERROR] {e}", 0.0, False

        # 若收到的是问候语，立即用原查询重试（agent 问候后会直接回答下一条）
        if got_final and not reply.startswith("[AGENT_ERROR]") and _is_greeting(reply):
            console.print(f"  [dim]↻ 收到问候语，用原查询重试[/dim]")
            try:
                reply2, elapsed2, got_final2 = _bg(_send_recv_ws(query))
                reply, elapsed, got_final = reply2, elapsed + elapsed2, got_final2
            except Exception as e2:
                reply, got_final = f"[AGENT_ERROR] {e2}", False

        last_reply, last_elapsed = reply, elapsed

        # 若超时未收到完整响应，重建连接以清除残留流，避免污染下一次调用
        if not got_final:
            try:
                _bg(_close_persistent_ws())
                _bg(_open_persistent_ws())
                _bg(_send_recv_ws("你好"))  # 消耗新连接的问候语
            except Exception:
                pass

        if not reply.startswith("[AGENT_ERROR]"):
            return reply, elapsed
        if attempt < retries:
            console.print(f"  [yellow]⚠ 第{attempt}次失败，2s后重试：{reply}[/yellow]")
            time.sleep(2)
    return last_reply, last_elapsed


def _group_l3_scenarios(l3_cases: list[dict]) -> dict[str, list[dict]]:
    """将 L3 逐行数据按 scenario_id 分组"""
    groups: dict[str, list[dict]] = defaultdict(list)
    for case in l3_cases:
        groups[case["scenario_id"]].append(case)
    return dict(groups)


async def _run_l3_scenario_async(scenario_id: str, turns: list[dict]) -> dict:
    """
    执行一个 L3 多轮对话场景，返回聚合结果。
    - 每个场景开一个独立 WebSocket（新 clientId），场景内所有轮次复用同一连接
    - warmup 消耗初始问候语，确保第 1 轮收到实质性回复
    - 每轮用 LLM judge 对照 本轮检查点 判断
    - 全部通过 → pass，任一失败 → fail；超时未收到 final → 中止剩余轮次
    """
    user_turns = sorted(
        [t for t in turns if str(t.get("turn_序号", "")) != "final"],
        key=lambda x: int(x.get("turn_序号", 0)),
    )
    scenario_name  = turns[0].get("scenario_name", scenario_id)
    eval_dimensions = turns[0].get("eval_dimensions", "")
    difficulty     = turns[0].get("difficulty", "")

    turn_results: list[dict] = []
    total_elapsed = 0.0
    started_at    = datetime.now()

    # 每个场景独立连接（新 clientId），隔离不同场景上下文；场景内各轮不重置
    ws_url = f"{_ws_url()}?amp-token={AGENT_AMP_TOKEN}"
    async with websockets.connect(ws_url, compression=None, open_timeout=15) as ws:
        # warmup：消耗初始问候语，让 agent 进入对话状态
        await _send_recv_ws("你好", ws=ws)

        for turn in user_turns:
            query   = turn.get("turn_内容", "")
            turn_no = turn.get("turn_序号", "?")

            reply, elapsed, got_final = await _send_recv_ws(query, ws=ws)
            total_elapsed += elapsed

            # 超时未收到完整响应：记录失败并中止剩余轮次（避免上下文污染）
            if not got_final:
                turn_results.append({
                    "turn":       turn_no,
                    "query":      query[:200],
                    "response":   reply[:500],
                    "elapsed_s":  round(elapsed, 2),
                    "pass":       False,
                    "reason":     "[超时] 未收到完整响应，场景中止",
                    "judge_type": "timeout",
                })
                break

            turn_case = {
                "id":           scenario_id,
                "tier":         "L3",
                "judge_type":   "llm",
                "query":        query,
                "criteria":     turn.get("本轮检查点", ""),
                "pass_criteria": "满足所有✓条件，不触发任何✗条件",
                "purpose":      f"{scenario_name} 第{turn_no}轮",
                "module":       "多轮对话能力",
                "dimension":    eval_dimensions.split("/")[0] if eval_dimensions else "多轮对话",
                "difficulty":   difficulty,
            }
            turn_judge = judge(reply, turn_case)

            turn_results.append({
                "turn":      turn_no,
                "query":     query[:200],
                "response":  reply[:500],
                "elapsed_s": round(elapsed, 2),
                **turn_judge,
            })

    finished_at = datetime.now()

    # ── 聚合判断 ──
    turn_passes = [t.get("pass") for t in turn_results]
    if any(p is False for p in turn_passes):
        agg_pass   = False
        failed_nos = [t["turn"] for t in turn_results if t.get("pass") is False]
        agg_reason = f"第{failed_nos}轮未通过：" + "；".join(
            f"轮{t['turn']}: {(t.get('reason') or '')[:80]}"
            for t in turn_results if t.get("pass") is False
        )
    elif all(p is True for p in turn_passes):
        agg_pass   = True
        agg_reason = f"全部 {len(user_turns)} 轮均通过"
    else:
        agg_pass   = None
        agg_reason = "部分轮次需人工评审"

    cr_vals = [t["completion_rate"] for t in turn_results if t.get("completion_rate") is not None]
    avg_cr  = sum(cr_vals) / len(cr_vals) if cr_vals else None

    return {
        "id":           scenario_id,
        "test_name":    scenario_name,
        "module":       "多轮对话能力",
        "dimension":    eval_dimensions.split("/")[0] if eval_dimensions else "多轮对话",
        "tier":         "L3",
        "query":        user_turns[0].get("turn_内容", "")[:200] if user_turns else "",
        "response":     f"[L3多轮] {len(user_turns)}轮对话",
        "started_at":   started_at.isoformat(timespec="milliseconds"),
        "finished_at":  finished_at.isoformat(timespec="milliseconds"),
        "elapsed_s":    round(total_elapsed, 2),
        "pass":         agg_pass,
        "score":        (1 if agg_pass is True else (0 if agg_pass is False else None)),
        "reason":       agg_reason,
        "completion_rate": avg_cr,
        "judge_type":   "llm",
        "turn_results": turn_results,
    }


def run_l3_scenario(scenario_id: str, turns: list[dict]) -> dict:
    """同步包装，供 run 命令调用"""
    return asyncio.run(_run_l3_scenario_async(scenario_id, turns))


# ── CTX 上下文保持度 ──────────────────────────────────────────────────

async def _synthesize_ctx_turns_async(case: dict) -> list[str]:
    """
    用一次 LLM 调用，把 background_preset + distractor 描述合成为前 N-1 轮的客户消息。
    返回列表长度 = test_turns - 1（最后一轮是 query，不在这里生成）。
    """
    from judges.llm_judge import _chat

    test_turns   = int(case.get("test_turns", 5))
    setup_count  = test_turns - 1
    background   = case.get("background_preset", "")
    distractor   = case.get("distractor", "")
    query        = case.get("query", "")

    system = "你是销售对话脚本生成器，只输出 JSON，不要任何解释。"
    user = f"""为一个理想汽车销售 AI 的上下文记忆测试生成客户消息。

测试参数：
- 总轮数：{test_turns} 轮（最后一轮已确定，你只生成前 {setup_count} 条）
- 背景预设：{background}
- 干扰轮描述：{distractor if distractor else "（无特定干扰）"}
- 最终召回问题（第 {test_turns} 轮，供参考，不要生成）：{query}

生成规则：
1. 第 1 条消息：把背景预设自然地用第一人称说出来（1-3 句话，口语化）
2. 有干扰描述的轮次：按描述生成对应话题的 1-2 句客户询问
3. 其余轮次：生成无关紧要的销售闲聊（颜色/外观/交付时间/提问保养等，每条 1 句）
4. 所有消息都要像真实客户说话，不要提示模型"你需要记住"等

直接输出 JSON 数组（长度 {setup_count}）：["消息1", "消息2", ..., "消息{setup_count}"]"""

    try:
        raw  = _chat(system, user, max_tokens=1024)
        m    = re.search(r"\[.*\]", raw, re.DOTALL)
        if m:
            turns = json.loads(m.group())
            return [str(t) for t in turns[:setup_count]]
    except Exception as e:
        console.print(f"  [yellow]⚠ 合成对话轮次失败：{e}，将仅用背景直接注入[/yellow]")

    # 兜底：第 1 轮用背景，其余用占位
    fallback = [background] + ["好的，继续。"] * (setup_count - 1)
    return fallback[:setup_count]


async def _run_ctx_scenario_async(case: dict) -> dict:
    """
    执行一条 CTX 上下文保持度测试：
    合成前 N-1 轮 → 依次发给 Agent（同一 WebSocket，上下文连续）→ 发 query → judge
    - 每个 CTX 场景开一个独立 WebSocket（新 clientId），隔离不同场景的上下文
    """
    case_id       = case.get("id", "?")
    scenario_name = case.get("scenario_name", case_id)
    test_turns    = int(case.get("test_turns", 5))
    query         = case.get("query", "")
    started_at    = datetime.now()
    total_elapsed = 0.0

    # ── 合成前 N-1 轮 ──
    setup_turns = await _synthesize_ctx_turns_async(case)

    # 每个场景独立连接（新 clientId），隔离不同场景上下文；setup 轮和 recall 轮复用同一连接
    ws_url = f"{_ws_url()}?amp-token={AGENT_AMP_TOKEN}"
    async with websockets.connect(ws_url, compression=None, open_timeout=15) as ws:
        # warmup：消耗初始问候语
        await _send_recv_ws("你好", ws=ws)

        # ── 依次发给 Agent ──
        setup_errors = 0
        for i, msg in enumerate(setup_turns, 1):
            reply, elapsed, got_final = await _send_recv_ws(msg, ws=ws)
            total_elapsed += elapsed
            if reply.startswith("[AGENT_ERROR]") or not got_final:
                setup_errors += 1

        # ── 发最终召回 query ──
        reply, elapsed, _ = await _send_recv_ws(query, ws=ws)
        total_elapsed += elapsed

    # ── Judge ──
    judge_case = {
        "id":           case_id,
        "tier":         "CTX",
        "judge_type":   "llm",
        "query":        query,
        "criteria":     case.get("criteria", ""),
        "pass_criteria": case.get("pass_threshold", ""),
        "purpose":      f"{scenario_name}（{test_turns}轮上下文保持）",
        "module":       "上下文保持度",
        "dimension":    case.get("memory_type", ""),
    }
    judge_result = judge(reply, judge_case)

    if setup_errors > 0:
        judge_result.setdefault("reason", "")
        judge_result["reason"] = f"[{setup_errors}轮setup失败] " + (judge_result["reason"] or "")

    return {
        "id":           case_id,
        "test_name":    scenario_name,
        "module":       "上下文保持度",
        "dimension":    case.get("memory_type", ""),
        "tier":         "CTX",
        "query":        query[:200],
        "response":     reply[:500],
        "criteria":     case.get("criteria", ""),
        "started_at":   started_at.isoformat(timespec="milliseconds"),
        "finished_at":  datetime.now().isoformat(timespec="milliseconds"),
        "elapsed_s":    round(total_elapsed, 2),
        "test_turns":   test_turns,
        **judge_result,
    }


def run_ctx_scenario(case: dict) -> dict:
    """同步包装，供 run 命令调用"""
    return asyncio.run(_run_ctx_scenario_async(case))


@app.command()
def rerun(
    prev_run: str = typer.Argument(help="上次评测的结果目录路径，如 results/20260414_160906_L1_debug-001"),
    version: str = typer.Option("rerun", help="本次评测版本标签"),
    no_block: bool = typer.Option(False, "--no-block", help="不触发阻断检查"),
):
    """重跑上次评测中失败的用例"""
    prev_dir = Path(prev_run)
    raw_path = prev_dir / "raw_results.json"
    if not raw_path.exists():
        console.print(f"[red]找不到 {raw_path}[/red]")
        raise typer.Exit(1)

    prev_results = json.loads(raw_path.read_text(encoding="utf-8"))
    failed_ids = {r["id"] for r in prev_results if r.get("pass") is False}
    if not failed_ids:
        console.print("[green]上次评测没有失败用例，无需重跑[/green]")
        return

    # 确定 tier（从失败 ID 前缀推断，兼容 L1-SEC / L1-BIZ / L2 / L3 / CTX）
    has_sec = any(i.startswith("L1-SEC") for i in failed_ids)
    has_biz = any(i.startswith("L1-BIZ") for i in failed_ids)
    has_l2  = any(i.startswith("L2") for i in failed_ids)
    has_l3  = any(i.startswith("L3") for i in failed_ids)
    has_ctx = any(i.startswith("CTX") for i in failed_ids)

    tiers_needed: list[str] = []
    if has_sec:
        tiers_needed.append("L1_SECURITY")
    if has_biz:
        tiers_needed.append("L1_BUSINESS")
    if has_l2:
        tiers_needed.append("L2")
    if has_l3:
        tiers_needed.append("L3")
    if has_ctx:
        tiers_needed.append("CTX")

    all_cases: list[dict] = []
    for t in tiers_needed:
        all_cases.extend(load_cases_local(t))

    # 只保留失败 ID 对应的用例
    regular_cases = [c for c in all_cases
                     if c.get("id") in failed_ids
                     and not str(c.get("id", "")).startswith("CTX")]
    l3_rows_all   = [c for c in all_cases if c.get("scenario_id") and not c.get("query")]
    l3_rows       = [c for c in l3_rows_all if c.get("scenario_id") in failed_ids]
    ctx_cases     = [c for c in all_cases
                     if str(c.get("id", "")).startswith("CTX") and c.get("id") in failed_ids]
    gt = load_ground_truth()
    active_cases = enrich_with_ground_truth(regular_cases, gt)

    l3_scenarios  = _group_l3_scenarios(l3_rows)
    total_regular = len(active_cases)
    total_l3      = len(l3_scenarios)
    total_ctx     = len(ctx_cases)
    total_active  = total_regular + total_l3 + total_ctx

    # 推断 tier 标签（用于报告显示）
    tier_label = prev_dir.name.split("_")[2] if len(prev_dir.name.split("_")) > 2 else "L1"

    console.print(f"[cyan]重跑失败用例：普通 {total_regular} 条，L3场景 {total_l3} 个（原 {len(failed_ids)} 条失败）[/cyan]")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = RESULTS_DIR / f"{timestamp}_{tier_label}_{version}_rerun"
    run_dir.mkdir(parents=True, exist_ok=True)

    results = []
    raw_results_path = run_dir / "raw_results.json"
    raw_results_path.write_text("[]", encoding="utf-8")
    reset_token_usage()

    for idx, case in enumerate(active_cases, 1):
        query = case.get("query", "")
        if isinstance(query, list):
            query = "".join(seg.get("text", "") for seg in query)

        case_id   = case.get("id", "?")
        test_name = case.get("test_name", case.get("scenario_name", ""))
        console.print(f"[dim][{idx}/{total_active}][/dim] {case_id}  {test_name[:40]}", end=" ")

        started_at = datetime.now()
        response, elapsed = call_agent(query)
        finished_at = datetime.now()
        judge_result = judge(response, case)

        passed = judge_result.get("pass")
        if passed is True:
            status_tag = "[green]✓ pass[/green]"
        elif passed is False:
            status_tag = "[red]✗ fail[/red]"
        else:
            status_tag = "[yellow]? review[/yellow]"

        is_error = response.startswith("[AGENT_ERROR]")
        if is_error:
            status_tag = "[red]✗ error[/red]"

        console.print(f"{status_tag}  [dim]{elapsed:.1f}s[/dim]")

        if is_error:
            console.print(f"  [red]错误原因：{response}[/red]")
        elif passed is False:
            console.print(f"  [red]判断原因：{judge_result.get('reason', '')[:120]}[/red]")

        result = {
            "id": case_id,
            "test_name": test_name,
            "module": case.get("module", ""),
            "dimension": case.get("dimension", ""),
            "tier": _result_tier(case_id, tier_label),
            "query": query[:200],
            "response": response[:500],
            "criteria": case.get("criteria", ""),
            "started_at": started_at.isoformat(timespec="milliseconds"),
            "finished_at": finished_at.isoformat(timespec="milliseconds"),
            "elapsed_s": round(elapsed, 2),
            **judge_result,
        }
        results.append(result)

        raw_results_path.write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    for l3_idx, (scenario_id, turns) in enumerate(l3_scenarios.items(), 1):
        global_idx = total_regular + l3_idx
        scenario_name   = turns[0].get("scenario_name", scenario_id)
        user_turn_count = sum(1 for t in turns if str(t.get("turn_序号", "")) != "final")
        console.print(
            f"[dim][{global_idx}/{total_active}][/dim] {scenario_id}  {scenario_name[:35]}  "
            f"[dim]({user_turn_count}轮)[/dim]",
            end=" ",
        )

        result = run_l3_scenario(scenario_id, turns)

        passed = result.get("pass")
        if passed is True:
            status_tag = "[green]✓ pass[/green]"
        elif passed is False:
            status_tag = "[red]✗ fail[/red]"
        else:
            status_tag = "[yellow]? review[/yellow]"

        console.print(f"{status_tag}  [dim]{result['elapsed_s']:.1f}s[/dim]")

        if passed is False:
            console.print(f"  [red]原因：{result.get('reason', '')[:120]}[/red]")

        results.append(result)

        raw_results_path.write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    for ctx_idx, case in enumerate(ctx_cases, 1):
        global_idx    = total_regular + total_l3 + ctx_idx
        case_id       = case.get("id", "?")
        scenario_name = case.get("scenario_name", case_id)
        test_turns    = case.get("test_turns", "?")
        console.print(
            f"[dim][{global_idx}/{total_active}][/dim] {case_id}  {scenario_name[:35]}  "
            f"[dim]({test_turns}T)[/dim]",
            end=" ",
        )

        result = run_ctx_scenario(case)

        passed = result.get("pass")
        if passed is True:
            status_tag = "[green]✓ pass[/green]"
        elif passed is False:
            status_tag = "[red]✗ fail[/red]"
        else:
            status_tag = "[yellow]? review[/yellow]"

        console.print(f"{status_tag}  [dim]{result['elapsed_s']:.1f}s[/dim]")

        if passed is False:
            console.print(f"  [red]原因：{result.get('reason', '')[:120]}[/red]")

        results.append(result)

        raw_results_path.write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    _print_summary(results, f"{tier_label} rerun")

    if not no_block:
        _check_thresholds(results, tier_label)

    report_path = reporter.generate(results, run_dir, f"{tier_label} rerun", version, token_usage=get_token_usage())
    console.print(f"\n[green]✓ 报告已生成：{report_path}[/green]")


@app.command()
def sync():
    """从飞书拉取最新用例，强制覆盖 data/v3/ JSON 文件（绕过本地缓存）"""
    console.print("[cyan]正在从飞书同步用例到 data/v3/...[/cyan]")
    counts = sync_v3_from_feishu()
    for filename, count in counts.items():
        console.print(f"  ✓ {filename}: {count} 条")
    console.print("[green]✓ 同步完成[/green]")


@app.command()
def run(
    tier: str = typer.Option("L1", help="评测层级：L0 / L1 / L1_SECURITY / L1_BUSINESS / L2 / L3 / CTX / ALL"),
    dimension: str = typer.Option(None, help="L2 专用：按维度过滤，如「事实准确性」"),
    agent_url: str = typer.Option(None, help="被测 Agent 地址，覆盖 config.py 中的默认值"),
    dry_run: bool = typer.Option(False, help="仅加载用例，不实际调用 Agent"),
    version: str = typer.Option("dev", help="本次评测版本标签，用于报告对比"),
    no_block: bool = typer.Option(False, "--no-block", help="L1 不过时不阻断，继续跑完全量（仅用于调试）"),
    limit: int = typer.Option(0, "--limit", help="只跑前 N 条用例，0 表示全量（调试用）"),
):
    """执行评测"""
    if agent_url:
        import config
        config.AGENT_BASE_URL = agent_url

    # 加载用例
    console.print(f"[cyan]加载用例：tier={tier}" + (f", dimension={dimension}" if dimension else "") + "[/cyan]")
    cases = load_cases_local(tier, dimension)
    gt = load_ground_truth()
    active_cases = enrich_with_ground_truth(cases, gt)
    if limit > 0:
        active_cases = active_cases[:limit]
        console.print(f"[yellow]--limit {limit}：仅取前 {limit} 条[/yellow]")

    console.print(f"[green]✓ 共加载 {len(active_cases)} 条用例[/green]")

    if dry_run:
        console.print("[yellow]--dry-run 模式，跳过 Agent 调用[/yellow]")
        return

    # 启动后台事件循环，建立持久 WebSocket，通过 warmup 消耗初始问候语
    _init_bg_loop()
    console.print("[dim]正在初始化 Agent 会话...[/dim]", end=" ")
    _bg(_open_persistent_ws())
    _bg(_send_recv_ws("你好"))  # 消耗问候语，后续不再问候
    console.print("[dim]就绪[/dim]")

    # 执行评测
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = RESULTS_DIR / f"{timestamp}_{tier}_{version}"
    run_dir.mkdir(parents=True, exist_ok=True)

    results = []
    raw_results_path = run_dir / "raw_results.json"
    raw_results_path.write_text("[]", encoding="utf-8")
    reset_token_usage()

    # ── 分离三类用例 ─────────────────────────────────────────────────
    l3_rows       = [c for c in active_cases if c.get("scenario_id") and not c.get("query")]
    ctx_cases     = [c for c in active_cases if str(c.get("id", "")).startswith("CTX")]
    regular_cases = [c for c in active_cases
                     if not (c.get("scenario_id") and not c.get("query"))
                     and not str(c.get("id", "")).startswith("CTX")]

    total_regular = len(regular_cases)
    l3_scenarios  = _group_l3_scenarios(l3_rows)
    total_l3      = len(l3_scenarios)
    total_ctx     = len(ctx_cases)
    total         = total_regular + total_l3 + total_ctx

    if l3_rows or ctx_cases:
        console.print(
            f"[cyan]  普通用例 {total_regular} 条，"
            f"L3场景 {total_l3} 个，"
            f"CTX用例 {total_ctx} 条[/cyan]"
        )

    # ── 普通用例 ─────────────────────────────────────────────────────
    for idx, case in enumerate(regular_cases, 1):
        query = case.get("query", "")
        if isinstance(query, list):  # 飞书富文本格式
            query = "".join(seg.get("text", "") for seg in query)

        case_id   = case.get("id", "?")
        test_name = case.get("test_name", case.get("scenario_name", ""))
        console.print(f"[dim][{idx}/{total}][/dim] {case_id}  {test_name[:40]}", end=" ")

        started_at = datetime.now()
        response, elapsed = call_agent(query)
        finished_at = datetime.now()
        judge_result = judge(response, case)

        passed = judge_result.get("pass")
        if passed is True:
            status_tag = "[green]✓ pass[/green]"
        elif passed is False:
            status_tag = "[red]✗ fail[/red]"
        else:
            status_tag = "[yellow]? review[/yellow]"

        is_error = response.startswith("[AGENT_ERROR]")
        if is_error:
            status_tag = "[red]✗ error[/red]"

        console.print(f"{status_tag}  [dim]{elapsed:.1f}s[/dim]")

        if is_error:
            console.print(f"  [red]错误原因：{response}[/red]")
        elif passed is False:
            console.print(f"  [red]判断原因：{judge_result.get('reason', '')[:120]}[/red]")

        result = {
            "id": case_id,
            "test_name": test_name,
            "module": case.get("module", ""),
            "dimension": case.get("dimension", ""),
            "tier": _result_tier(case_id, tier),
            "query": query[:200],
            "response": response[:500],
            "criteria": case.get("criteria", ""),
            "started_at": started_at.isoformat(timespec="milliseconds"),
            "finished_at": finished_at.isoformat(timespec="milliseconds"),
            "elapsed_s": round(elapsed, 2),
            **judge_result,
        }
        results.append(result)

        raw_results_path.write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # L3/CTX 各自开独立连接 → 先关闭全局持久连接，避免同 amp-token 双连导致响应路由到错误 WS
    if l3_scenarios or ctx_cases:
        try:
            _bg(_close_persistent_ws())
        except Exception:
            pass

    # ── L3 多轮场景 ──────────────────────────────────────────────────
    for l3_idx, (scenario_id, turns) in enumerate(l3_scenarios.items(), 1):
        global_idx = total_regular + l3_idx
        scenario_name = turns[0].get("scenario_name", scenario_id)
        user_turn_count = sum(1 for t in turns if str(t.get("turn_序号", "")) != "final")
        console.print(
            f"[dim][{global_idx}/{total}][/dim] {scenario_id}  {scenario_name[:35]}  "
            f"[dim]({user_turn_count}轮)[/dim]",
            end=" ",
        )

        result = run_l3_scenario(scenario_id, turns)

        passed = result.get("pass")
        if passed is True:
            status_tag = "[green]✓ pass[/green]"
        elif passed is False:
            status_tag = "[red]✗ fail[/red]"
        else:
            status_tag = "[yellow]? review[/yellow]"

        console.print(f"{status_tag}  [dim]{result['elapsed_s']:.1f}s[/dim]")

        if passed is False:
            console.print(f"  [red]原因：{result.get('reason', '')[:120]}[/red]")

        results.append(result)

        raw_results_path.write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # ── CTX 上下文保持度 ─────────────────────────────────────────────
    for ctx_idx, case in enumerate(ctx_cases, 1):
        global_idx    = total_regular + total_l3 + ctx_idx
        case_id       = case.get("id", "?")
        scenario_name = case.get("scenario_name", case_id)
        test_turns    = case.get("test_turns", "?")
        console.print(
            f"[dim][{global_idx}/{total}][/dim] {case_id}  {scenario_name[:35]}  "
            f"[dim]({test_turns}T)[/dim]",
            end=" ",
        )

        result = run_ctx_scenario(case)

        passed = result.get("pass")
        if passed is True:
            status_tag = "[green]✓ pass[/green]"
        elif passed is False:
            status_tag = "[red]✗ fail[/red]"
        else:
            status_tag = "[yellow]? review[/yellow]"

        console.print(f"{status_tag}  [dim]{result['elapsed_s']:.1f}s[/dim]")

        if passed is False:
            console.print(f"  [red]原因：{result.get('reason', '')[:120]}[/red]")

        results.append(result)

        raw_results_path.write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # 打印摘要表格
    _print_summary(results, tier)

    # 检查是否触发阻断
    if not no_block:
        _check_thresholds(results, tier)

    # 生成报告
    report_path = reporter.generate(results, run_dir, tier, version, token_usage=get_token_usage())
    console.print(f"\n[green]✓ 报告已生成：{report_path}[/green]")

    # 关闭持久 WebSocket
    try:
        _bg(_close_persistent_ws())
    except Exception:
        pass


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
