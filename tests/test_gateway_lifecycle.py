# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Gateway lifecycle regressions: fatal closes, close, token form."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from types import TracebackType
from typing import Any

import httpx
import pytest
from websockets.exceptions import ConnectionClosed
from websockets.frames import Close

from discoherence import Client, Intents, RESTClient
from discoherence.errors import GatewayError
from discoherence.gateway import GatewayClient, GatewayState, identify_payload, resume_payload


def test_bot_token_must_be_raw_everywhere() -> None:
    identify = identify_payload("token", Intents.GUILDS)
    assert identify["d"]["token"] == "token"
    state = GatewayState(session_id="s1", sequence=1)
    assert resume_payload("token", state)["d"]["token"] == "token"
    for token in ("Bot token", " token", "token "):
        with pytest.raises(ValueError, match="raw bot token"):
            identify_payload(token, Intents.GUILDS)


async def test_rest_adds_bot_prefix_to_raw_token() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"id": "1", "username": "bot", "discriminator": "0"})

    rest = RESTClient("token", transport=httpx.MockTransport(handler))
    await rest.get_current_user()
    assert seen["auth"] == "Bot token"
    await rest.close()


async def _noop_dispatch(event: str, data: dict[str, Any]) -> None:
    return None


class FakeSocket:
    """Minimal async websocket stand-in driven by a script."""

    def __init__(self, frames: list[str], *, block: bool = False) -> None:
        self.frames = frames
        self.block = block
        self.sent: list[str] = []
        self.closed = asyncio.Event()

    async def __aenter__(self) -> FakeSocket:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    def __aiter__(self) -> AsyncIterator[str]:
        return self._iterate()

    async def _iterate(self) -> AsyncIterator[str]:
        for frame in self.frames:
            yield frame
        if self.block:
            await self.closed.wait()

    async def send(self, data: str) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000) -> None:
        del code
        self.closed.set()


async def test_gateway_fatal_close_code_stops_instead_of_reconnecting() -> None:
    attempts = 0

    class FatalSocket(FakeSocket):
        async def _iterate(self) -> AsyncIterator[str]:
            raise ConnectionClosed(Close(4004, "authentication failed"), None)
            yield ""  # pragma: no cover

    def connect(url: str) -> FakeSocket:
        nonlocal attempts
        attempts += 1
        return FatalSocket([])

    gateway = GatewayClient(
        token="token", intents=Intents.GUILDS, on_dispatch=_noop_dispatch, connector=connect
    )
    with pytest.raises(GatewayError) as caught:
        await asyncio.wait_for(gateway.run("wss://gateway.example"), timeout=2)
    assert caught.value.close_code == 4004
    assert caught.value.fatal
    assert attempts == 1


async def test_gateway_close_interrupts_live_session() -> None:
    hello = json.dumps({"op": 10, "d": {"heartbeat_interval": 41250}})
    socket = FakeSocket([hello], block=True)
    gateway = GatewayClient(
        token="token",
        intents=Intents.GUILDS,
        on_dispatch=_noop_dispatch,
        connector=lambda _url: socket,
    )
    task = asyncio.create_task(gateway.run("wss://gateway.example"))
    for _ in range(100):
        if socket.sent:
            break
        await asyncio.sleep(0.01)
    assert socket.sent, "identify was never sent"
    await gateway.aclose()
    await asyncio.wait_for(task, timeout=2)


async def test_malformed_dispatch_routes_to_on_error() -> None:
    client = Client(intents=Intents.default())
    errors: list[str] = []

    @client.event
    async def on_error(event: str, exc: Exception) -> None:
        errors.append(f"{event}:{type(exc).__name__}")

    await client.handle_dispatch("MESSAGE_CREATE", {"id": "10"})
    assert errors == ["message_create:KeyError"]
