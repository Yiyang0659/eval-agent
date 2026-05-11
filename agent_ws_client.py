"""
独立的 Agent WebSocket 客户端。
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid

import websockets
from websockets.exceptions import ConnectionClosed

from agent_parser import is_greeting, looks_intermediate, parse_ws_message
from config import AGENT_AMP_TOKEN, AGENT_TIMEOUT, AGENT_WS_URL


OPEN_STATE_VALUE = 1


class AgentWebSocketClient:
    def __init__(
        self,
        ws_url: str = AGENT_WS_URL,
        amp_token: str = AGENT_AMP_TOKEN,
        timeout: int = AGENT_TIMEOUT,
        warmup_message: str = "你好",
    ) -> None:
        self.ws_url = ws_url
        self.amp_token = amp_token
        self.timeout = timeout
        self.warmup_message = warmup_message
        self._ws = None

    def _build_ws_url(self) -> str:
        """
        为每次建连生成新的 clientId，避免复用旧会话。
        """
        match = re.match(r"^(wss?://[^/]+/ws/relay/)\d+(/\S*)$", self.ws_url)
        url = self.ws_url
        if match:
            unique_id = uuid.uuid4().int >> 96
            url = f"{match.group(1)}{unique_id}{match.group(2)}"

        separator = "&" if "?" in url else "?"
        return f"{url}{separator}amp-token={self.amp_token}"

    def _is_open(self) -> bool:
        if self._ws is None:
            return False
        state = getattr(self._ws, "state", None)
        return getattr(state, "value", None) == OPEN_STATE_VALUE

    async def connect(self) -> None:
        if self._is_open():
            return
        self._ws = await websockets.connect(
            self._build_ws_url(),
            compression=None,
            open_timeout=15,
        )

    async def close(self) -> None:
        if not self._ws:
            return

        try:
            if self._is_open():
                await self._ws.close()
        finally:
            self._ws = None

    async def reconnect(self) -> None:
        await self.close()
        await self.connect()
        await self.warmup()

    async def __aenter__(self) -> "AgentWebSocketClient":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    async def warmup(self) -> None:
        if not self.warmup_message:
            return
        await self._send_recv(self.warmup_message)

    async def _drain(self) -> None:
        """
        发下一条消息前，清空上一次残留在缓冲区里的包。
        """
        if not self._is_open():
            return

        while True:
            try:
                await asyncio.wait_for(self._ws.recv(), timeout=1.5)
            except asyncio.TimeoutError:
                break
            except ConnectionClosed:
                break

    async def _send_recv(self, query: str) -> tuple[str, float, bool]:
        """
        发送一条消息并等待完整回复。
        """
        if not self._is_open():
            return "[AGENT_ERROR] WebSocket 未连接", 0.0, False

        await self._drain()

        recv_timeout = max(self.timeout * 2, 120)
        grace_after_final = 20
        start = time.time()

        await self._ws.send(
            json.dumps(
                {
                    "type": "req",
                    "id": str(uuid.uuid4()),
                    "method": "chat.send",
                    "params": {"message": query},
                }
            )
        )

        full_text = ""
        got_final = False
        after_intermediate = False
        deadline = time.time() + recv_timeout

        while time.time() < deadline:
            remaining = deadline - time.time()
            if got_final:
                remaining = min(remaining, grace_after_final)

            try:
                raw = await asyncio.wait_for(self._ws.recv(), timeout=remaining)
            except asyncio.TimeoutError:
                break
            except ConnectionClosed as exc:
                return f"[AGENT_ERROR] {exc}", time.time() - start, False

            try:
                parsed = parse_ws_message(raw)
            except Exception as exc:
                return f"[AGENT_ERROR] 解析消息失败: {exc}", time.time() - start, False

            if parsed.kind == "delta":
                if parsed.delta:
                    full_text += parsed.delta
                    if got_final:
                        got_final = False
                continue

            if parsed.kind == "final":
                if parsed.final_text:
                    full_text = parsed.final_text
                if not full_text:
                    continue

                if after_intermediate:
                    got_final = True
                    break

                if looks_intermediate(full_text):
                    after_intermediate = True
                    got_final = False
                    continue

                got_final = True
                continue

            if parsed.kind == "error":
                return (
                    f"[AGENT_ERROR] {parsed.error_message}",
                    time.time() - start,
                    False,
                )

        return full_text or "[AGENT_ERROR] 无回复", time.time() - start, got_final

    async def ask(self, query: str, retries: int = 3) -> tuple[str, float]:
        """
        对外暴露的高层调用接口。
        """
        last_reply = ""
        last_elapsed = 0.0

        for attempt in range(1, retries + 1):
            try:
                if not self._is_open():
                    await self.connect()
                    await self.warmup()

                reply, elapsed, got_final = await self._send_recv(query)
            except Exception as exc:
                reply, elapsed, got_final = f"[AGENT_ERROR] {exc}", 0.0, False

            if got_final and not reply.startswith("[AGENT_ERROR]") and is_greeting(reply):
                retry_reply, retry_elapsed, retry_final = await self._send_recv(query)
                reply = retry_reply
                elapsed += retry_elapsed
                got_final = retry_final

            last_reply = reply
            last_elapsed = elapsed

            if got_final and not reply.startswith("[AGENT_ERROR]"):
                return reply, elapsed

            if not got_final:
                try:
                    await self.reconnect()
                except Exception:
                    pass

            if attempt < retries:
                await asyncio.sleep(2)

        return last_reply, last_elapsed
