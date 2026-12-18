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
from contextlib import AbstractAsyncContextManager, suppress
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
    REQUEST_SOUNDBOARD_SOUNDS = 31
    REQUEST_CHANNEL_INFO = 43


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
type Connector = Callable[[str], AbstractAsyncContextManager[Any]]

# Close codes after which the session cannot be resumed, so the next
# connection must identify again instead of replaying a dead session.
_NO_RESUME_CLOSE_CODES = frozenset({4007, 4009})


@dataclass(slots=True)
class GatewayClient:
    """One gateway connection with resume and exponential backoff.

    Fatal close codes (authentication, intents, sharding) raise
    ``GatewayError`` instead of reconnecting forever. ``aclose``
    interrupts a live session and a pending reconnect sleep alike.
    ``connector`` is injectable so the lifecycle is testable offline;
    it receives the full gateway URL and returns an async context
    manager yielding the websocket.
    """

    token: str
    intents: Intents
    on_dispatch: DispatchHandler
    state: GatewayState = field(default_factory=GatewayState)
    max_reconnect_delay: float = 60.0
    connector: Connector | None = None
    shard: tuple[int, int] | None = None
    identify_gate: Callable[[], Awaitable[None]] | None = None
    _closed: bool = False
    _ws: Any = None
    _close_event: asyncio.Event | None = None

    def __post_init__(self) -> None:
        self.token = normalize_bot_token(self.token)

    async def run(self, gateway_url: str) -> None:
        from websockets.exceptions import ConnectionClosed

        if self._close_event is None:
            self._close_event = asyncio.Event()
        if self._closed:
            self._close_event.set()
            return
        connect: Connector = self.connector or self._default_connector
        delay = 1.0
        url = gateway_url
        while not self._closed:
            try:
                async with connect(f"{url}/?v=10&encoding=json") as ws:
                    delay = 1.0
                    await self._session(ws)
            except ConnectionClosed as exc:
                if self._closed:
                    return
                close = exc.rcvd or exc.sent
                code = close.code if close is not None else 1006
                reason = close.reason if close is not None else ""
                error = GatewayError(
                    f"gateway closed with code {code}: {reason}",
                    close_code=code,
                )
                if error.fatal:
                    raise error from exc
                if code in _NO_RESUME_CLOSE_CODES:
                    self.state.on_invalid_session(resumable=False)
            except GatewayError as exc:
                if exc.fatal:
                    raise
            except Exception:
                if self._closed:
                    return
            if self._closed:
                return
            url = self.state.resume_url or gateway_url
            with suppress(TimeoutError):
                await asyncio.wait_for(
                    self._close_event.wait(),
                    timeout=delay * random.uniform(0.5, 1.0),  # noqa: S311
                )
            delay = min(delay * 2, self.max_reconnect_delay)

    @staticmethod
    def _default_connector(url: str) -> AbstractAsyncContextManager[Any]:
        import websockets

        return websockets.connect(url)

    async def send(self, opcode: Opcode, data: Json) -> None:
        """Send one gateway payload on the live connection."""
        if self._ws is None:
            raise GatewayError("gateway is not connected")
        await self._ws.send(json.dumps({"op": int(opcode), "d": data}))

    def close(self) -> None:
        """Request shutdown; interrupts the session if a loop is running."""
        self._closed = True
        if self._close_event is not None:
            self._close_event.set()
        if self._ws is not None:
            with suppress(RuntimeError):
                asyncio.get_running_loop().create_task(self._ws.close())

    async def aclose(self) -> None:
        """Shut down now, closing the live websocket if there is one."""
        self._closed = True
        if self._close_event is not None:
            self._close_event.set()
        if self._ws is not None:
            await self._ws.close()

    async def _session(self, ws: Any) -> None:
        heartbeat_task: asyncio.Task[None] | None = None
        self._ws = ws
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
                        if self.identify_gate is not None:
                            await self.identify_gate()
                        await ws.send(
                            json.dumps(identify_payload(self.token, self.intents, shard=self.shard))
                        )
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
            self._ws = None
            if heartbeat_task is not None:
                heartbeat_task.cancel()
                with suppress(asyncio.CancelledError):
                    await heartbeat_task

    async def _heartbeat(self, ws: Any) -> None:
        from websockets.exceptions import ConnectionClosed

        interval = (self.state.heartbeat_interval_ms or 41250) / 1000
        await asyncio.sleep(interval * random.uniform(0, 1))  # noqa: S311
        while not self._closed:
            if not self.state.heartbeat_due():
                await ws.close(code=4000)
                return
            try:
                await ws.send(json.dumps({"op": Opcode.HEARTBEAT, "d": self.state.sequence}))
            except ConnectionClosed:
                return
            await asyncio.sleep(interval)


def shard_for_guild(guild_id: int, shard_count: int) -> int:
    """Discord's guild-to-shard routing formula."""
    if shard_count < 1:
        raise ValueError("shard_count must be positive")
    return (guild_id >> 22) % shard_count


class IdentifyLimiter:
    """One identify per bucket per five seconds.

    Buckets are ``shard_id % max_concurrency``; shards in different
    buckets may identify concurrently. The clock and sleeper are
    injectable for offline tests.
    """

    def __init__(
        self,
        max_concurrency: int = 1,
        *,
        interval: float = 5.0,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be positive")
        self.max_concurrency = max_concurrency
        self.interval = interval
        self._clock = clock or __import__("time").monotonic
        self._sleep = sleep
        self._locks: dict[int, asyncio.Lock] = {}
        self._next_at: dict[int, float] = {}

    async def acquire(self, shard_id: int) -> None:
        bucket = shard_id % self.max_concurrency
        lock = self._locks.setdefault(bucket, asyncio.Lock())
        async with lock:
            now = self._clock()
            wait = self._next_at.get(bucket, 0.0) - now
            if wait > 0:
                await self._sleep(wait)
                now = self._clock()
            self._next_at[bucket] = now + self.interval
