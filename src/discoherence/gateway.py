# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Gateway v10 client: heartbeat, resume, bounded reconnect.

Protocol state is a pure reducer (``GatewayState``) so the hard parts
-- sequence tracking, resume decisions, zombie detection -- are unit
testable without a socket.
"""

from __future__ import annotations

import asyncio
import json
import random
import sys
import typing
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from discoherence._token import normalize_bot_token
from discoherence.errors import GatewayError
from discoherence.flags import Intents
from discoherence.models import Json


class Opcode(IntEnum):
    DISPATCH = 0
    HEARTBEAT = 1
    IDENTIFY = 2
    PRESENCE_UPDATE = 3
    VOICE_STATE_UPDATE = 4
    RESUME = 6
    RECONNECT = 7
    REQUEST_GUILD_MEMBERS = 8
    INVALID_SESSION = 9
    HELLO = 10
    HEARTBEAT_ACK = 11


@dataclass(slots=True)
class GatewayState:
    """Pure gateway session state."""

    session_id: str | None = None
    resume_url: str | None = None
    sequence: int | None = None
    heartbeat_interval_ms: float | None = None
    awaiting_ack: bool = False
    missed_acks: int = 0

    @property
    def can_resume(self) -> bool:
        return self.session_id is not None and self.sequence is not None

    def on_dispatch(self, sequence: int, event: str, data: Json) -> None:
        self.sequence = sequence
        if event == "READY":
            self.session_id = str(data["session_id"])
            url = data.get("resume_gateway_url")
            self.resume_url = str(url) if url else None

    def on_hello(self, interval_ms: float) -> None:
        self.heartbeat_interval_ms = interval_ms
        self.awaiting_ack = False
        self.missed_acks = 0

    def heartbeat_due(self) -> bool:
        """Record a heartbeat tick; False means the connection is a zombie."""
        if self.awaiting_ack:
            self.missed_acks += 1
            return self.missed_acks < 2
        self.awaiting_ack = True
        return True

    def on_ack(self) -> None:
        self.awaiting_ack = False
        self.missed_acks = 0

    def on_invalid_session(self, resumable: bool) -> None:
        if not resumable:
            self.session_id = None
            self.sequence = None
            self.resume_url = None


def identify_payload(token: str, intents: Intents, *, shard: tuple[int, int] | None = None) -> Json:
    data: Json = {
        "token": normalize_bot_token(token),
        "intents": int(intents),
        "properties": {"os": sys.platform, "browser": "discoherence", "device": "discoherence"},
    }
    if shard is not None:
        data["shard"] = [shard[0], shard[1]]
    return {"op": Opcode.IDENTIFY, "d": data}


def resume_payload(token: str, state: GatewayState) -> Json:
    if not state.can_resume:
        raise GatewayError("cannot resume without session and sequence")
    return {
        "op": Opcode.RESUME,
        "d": {
            "token": normalize_bot_token(token),
            "session_id": state.session_id,
            "seq": state.sequence,
        },
    }


type DispatchHandler = Callable[[str, Json], Awaitable[None]]


@dataclass(slots=True)
class GatewayClient:
    """One gateway connection with resume and exponential backoff."""

    token: str
    intents: Intents
    on_dispatch: DispatchHandler
    state: GatewayState = field(default_factory=GatewayState)
    max_reconnect_delay: float = 60.0
    _closed: bool = False

    async def run(self, gateway_url: str) -> None:
        import websockets

        delay = 1.0
        url = gateway_url
        while not self._closed:
            try:
                async with websockets.connect(f"{url}/?v=10&encoding=json") as ws:
                    delay = 1.0
                    await self._session(ws)
            except GatewayError as exc:
                if exc.fatal:
                    raise
            except Exception:
                if self._closed:
                    return
            if self._closed:
                return
            url = self.state.resume_url or gateway_url
            await asyncio.sleep(delay * random.uniform(0.5, 1.0))  # noqa: S311
            delay = min(delay * 2, self.max_reconnect_delay)

    def close(self) -> None:
        self._closed = True

    async def _session(self, ws: Any) -> None:
        heartbeat_task: asyncio.Task[None] | None = None
        try:
            async for raw in ws:
                payload = typing.cast("Json", json.loads(raw))
                op = Opcode(int(typing.cast("int", payload["op"])))
                data = payload.get("d")
                if op is Opcode.HELLO:
                    assert isinstance(data, dict)
                    self.state.on_hello(float(typing.cast("float", data["heartbeat_interval"])))
                    heartbeat_task = asyncio.create_task(self._heartbeat(ws))
                    if self.state.can_resume:
                        await ws.send(json.dumps(resume_payload(self.token, self.state)))
                    else:
                        await ws.send(json.dumps(identify_payload(self.token, self.intents)))
                elif op is Opcode.DISPATCH:
                    assert isinstance(data, dict)
                    event = str(payload["t"])
                    self.state.on_dispatch(
                        int(typing.cast("int", payload["s"])), event, typing.cast("Json", data)
                    )
                    await self.on_dispatch(event, typing.cast("Json", data))
                elif op is Opcode.HEARTBEAT_ACK:
                    self.state.on_ack()
                elif op is Opcode.HEARTBEAT:
                    await ws.send(json.dumps({"op": Opcode.HEARTBEAT, "d": self.state.sequence}))
                elif op is Opcode.RECONNECT:
                    return
                elif op is Opcode.INVALID_SESSION:
                    self.state.on_invalid_session(bool(data))
                    return
        finally:
            if heartbeat_task is not None:
                heartbeat_task.cancel()

    async def _heartbeat(self, ws: Any) -> None:
        interval = (self.state.heartbeat_interval_ms or 41250) / 1000
        await asyncio.sleep(interval * random.uniform(0, 1))  # noqa: S311
        while True:
            if not self.state.heartbeat_due():
                await ws.close(code=4000)
                return
            await ws.send(json.dumps({"op": Opcode.HEARTBEAT, "d": self.state.sequence}))
            await asyncio.sleep(interval)
