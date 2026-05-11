"""
WebSocket 消息解析工具。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any


INTERMEDIATE_PATTERNS = (
    r"让我先读取",
    r"让我先查",
    r"先调用",
    r"正在调用",
)


@dataclass(slots=True)
class ParsedWsMessage:
    kind: str
    delta: str = ""
    final_text: str = ""
    error_message: str = ""
    raw_event: str = ""


def looks_intermediate(text: str) -> bool:
    """
    判断 final 内容是否是工具调用过程中的中间态，而非真正答案。
    """
    stripped = text.strip()
    if not stripped:
        return False

    if stripped.endswith("：") or stripped.endswith(":"):
        return True

    return any(re.search(pattern, stripped) for pattern in INTERMEDIATE_PATTERNS)


def is_greeting(text: str) -> bool:
    """
    判断回复是否只是开场问候语。
    """
    stripped = text.strip()
    return (
        stripped.startswith("你好！我是")
        or stripped.startswith("您好！我是")
        or stripped.startswith("你好，我是")
        or stripped.startswith("您好，我是")
    )


def extract_text_content(content: list[dict[str, Any]]) -> str:
    """
    从 chat.final 的 content 数组中提取纯文本。
    """
    return "".join(
        item.get("text", "")
        for item in content
        if isinstance(item, dict) and item.get("type") == "text"
    )


def parse_ws_message(raw: str) -> ParsedWsMessage:
    """
    将原始 WebSocket JSON 消息解析成统一结构。
    """
    message = json.loads(raw)
    payload = message.get("payload", {}) or {}
    event = message.get("event", "")

    if event == "agent":
        delta = payload.get("data", {}).get("delta", "") or ""
        return ParsedWsMessage(kind="delta", delta=delta, raw_event=event)

    if event == "chat" and payload.get("state") == "final":
        content = payload.get("message", {}).get("content", [])
        return ParsedWsMessage(
            kind="final",
            final_text=extract_text_content(content),
            raw_event=event,
        )

    if event == "openclaw.error":
        return ParsedWsMessage(
            kind="error",
            error_message=payload.get("message", "ws error"),
            raw_event=event,
        )

    return ParsedWsMessage(kind="other", raw_event=event)
