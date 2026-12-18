# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Offline REST and gateway tests with injected transports and clocks."""

from __future__ import annotations

import httpx
import pytest

from discoherence import Client, Intents, RESTClient, Snowflake
from discoherence.errors import HTTPError
from discoherence.gateway import GatewayState, identify_payload, resume_payload
from discoherence.ratelimit import RateLimiter


async def test_rest_send_message_and_headers() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["path"] = request.url.path
        return httpx.Response(
            200,
            json={
                "id": "999",
                "channel_id": "123",
                "author": {"id": "1", "username": "bot", "discriminator": "0"},
                "content": "hi",
                "timestamp": "2026-12-18T00:00:00+00:00",
            },
            headers={"x-ratelimit-bucket": "abc", "x-ratelimit-remaining": "4"},
        )

    rest = RESTClient("token", transport=httpx.MockTransport(handler))
    message = await rest.send_message(Snowflake(123), "hi")
    assert message.content == "hi"
    assert seen["auth"] == "Bot token"
    assert seen["path"] == "/api/v10/channels/123/messages"
    await rest.close()


async def test_rest_construction_ignores_bracketed_ipv6_no_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # httpx raises InvalidURL for bracketed IPv6 NO_PROXY entries when it
    # trusts the environment. Environment proxy settings are opt-in, so
    # construction must not depend on them.
    monkeypatch.setenv("NO_PROXY", "localhost,[::1]")
    monkeypatch.setenv("no_proxy", "localhost,[::1]")
    rest = RESTClient("token")
    await rest.close()
    proxied = RESTClient("token", proxy="http://127.0.0.1:8080", verify=True)
    await proxied.close()


async def test_rest_list_current_user_guilds() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["params"] = dict(request.url.params)
        return httpx.Response(
            200,
            json=[
                {
                    "id": "7",
                    "name": "empty",
                    "approximate_member_count": 2,
                    "approximate_presence_count": 1,
                }
            ],
        )

    rest = RESTClient("token", transport=httpx.MockTransport(handler))
    guilds = await rest.list_current_user_guilds(after=Snowflake(6), limit=50, with_counts=True)
    assert seen["path"] == "/api/v10/users/@me/guilds"
    assert seen["params"] == {"limit": "50", "with_counts": "true", "after": "6"}
    assert guilds[0].name == "empty"
    assert guilds[0].member_count == 2
    assert guilds[0].presence_count == 1
    with pytest.raises(ValueError, match="between 1 and 200"):
        await rest.list_current_user_guilds(limit=201)
    await rest.close()


async def test_rest_429_retries_then_succeeds() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                429, json={"retry_after": 0.01, "global": False, "message": "slow down"}
            )
        return httpx.Response(200, json={"id": "1", "username": "bot", "discriminator": "0"})

    rest = RESTClient("token", transport=httpx.MockTransport(handler))
    user = await rest.get_current_user()
    assert user.username == "bot"
    assert calls == 2
    await rest.close()


async def test_rest_error_carries_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"code": 50013, "message": "Missing Permissions"})

    rest = RESTClient("token", transport=httpx.MockTransport(handler))
    with pytest.raises(HTTPError) as caught:
        await rest.get_current_user()
    assert caught.value.code == 50013
    await rest.close()


async def test_rate_limiter_waits_for_bucket_reset() -> None:
    now = [100.0]
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(clock=lambda: now[0], sleep=fake_sleep)
    limiter.update(
        "/channels/1/messages",
        {
            "x-ratelimit-bucket": "b1",
            "x-ratelimit-remaining": "0",
            "x-ratelimit-reset-after": "2.5",
        },
    )
    await limiter.acquire("/channels/1/messages")
    assert slept == [2.5]


def test_gateway_resume_state() -> None:
    state = GatewayState()
    assert not state.can_resume
    state.on_dispatch(42, "READY", {"session_id": "s1", "resume_gateway_url": "wss://x"})
    assert state.can_resume
    payload = resume_payload("token", state)
    assert payload["d"] == {"token": "token", "session_id": "s1", "seq": 42}
    state.on_invalid_session(resumable=False)
    assert not state.can_resume


def test_gateway_zombie_detection() -> None:
    state = GatewayState()
    state.on_hello(41250)
    assert state.heartbeat_due()
    assert state.heartbeat_due()
    assert not state.heartbeat_due()
    state.on_ack()
    assert state.heartbeat_due()


def test_identify_payload_intents() -> None:
    payload = identify_payload("token", Intents.GUILDS | Intents.GUILD_MESSAGES)
    assert payload["op"] == 2
    assert payload["d"]["intents"] == (1 | 1 << 9)


async def test_client_dispatch_message_and_cache() -> None:
    client = Client(intents=Intents.default())
    received: list[str] = []

    @client.event
    async def on_message(message: object) -> None:
        received.append(message.content)  # type: ignore[attr-defined]

    await client.handle_dispatch(
        "MESSAGE_CREATE",
        {
            "id": "10",
            "channel_id": "20",
            "author": {"id": "30", "username": "u", "discriminator": "0"},
            "content": "hello",
            "timestamp": "2026-12-18T00:00:00+00:00",
        },
    )
    assert received == ["hello"]
    assert client.get_user(Snowflake(30)) is not None


async def test_client_handler_error_routed_not_fatal() -> None:
    client = Client(intents=Intents.default())
    errors: list[str] = []

    @client.event
    async def on_message(message: object) -> None:
        raise RuntimeError("boom")

    @client.event
    async def on_error(event: str, exc: Exception) -> None:
        errors.append(f"{event}:{exc}")

    await client.handle_dispatch(
        "MESSAGE_CREATE",
        {
            "id": "10",
            "channel_id": "20",
            "author": {"id": "30", "username": "u", "discriminator": "0"},
            "content": "hello",
            "timestamp": "2026-12-18T00:00:00+00:00",
        },
    )
    assert errors == ["message:boom"]
