# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""HTTP interactions endpoint: signature verification and dispatch."""

from __future__ import annotations

import json
from typing import Any

import pytest
from nacl.signing import SigningKey

from discoherence import Client, Intents, Interaction, verify_interaction_signature


def signed(
    key: SigningKey, payload: dict[str, Any], timestamp: str = "1700000000"
) -> tuple[bytes, str, str]:
    body = json.dumps(payload).encode()
    signature = key.sign(timestamp.encode() + body).signature.hex()
    return body, signature, timestamp


def payload(kind: int, data: dict[str, Any] | None = None) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "id": "100",
        "type": kind,
        "token": "tok",
        "application_id": "42",
        "guild_id": "7",
        "channel_id": "8",
        "user": {"id": "9", "username": "u", "discriminator": "0"},
    }
    if data is not None:
        raw["data"] = data
    return raw


def test_verify_interaction_signature_accepts_and_rejects() -> None:
    key = SigningKey.generate()
    public_key = key.verify_key.encode().hex()
    body, signature, timestamp = signed(key, payload(1))
    assert verify_interaction_signature(public_key, signature, timestamp, body)
    assert not verify_interaction_signature(public_key, "00" * 64, timestamp, body)
    assert not verify_interaction_signature(public_key, signature, timestamp, body + b" ")
    assert not verify_interaction_signature(public_key, None, timestamp, body)
    assert not verify_interaction_signature(public_key, signature, None, body)
    assert not verify_interaction_signature(public_key, "not-hex", timestamp, body)


async def test_http_ping_returns_pong_in_response_body() -> None:
    key = SigningKey.generate()
    client = Client(intents=Intents.default())
    body, signature, timestamp = signed(key, payload(1))
    result = await client.handle_http_interaction(
        body,
        public_key=key.verify_key.encode().hex(),
        signature=signature,
        timestamp=timestamp,
    )
    assert result.status == 200
    assert result.body == {"type": 1}


async def test_http_slash_command_responds_without_rest_or_token() -> None:
    key = SigningKey.generate()
    client = Client(intents=Intents.default())

    @client.command(description="Ping the bot")
    async def ping(interaction: Interaction) -> None:
        await interaction.respond("pong")

    body, signature, timestamp = signed(key, payload(2, {"name": "ping", "type": 1, "options": []}))
    result = await client.handle_http_interaction(
        body,
        public_key=key.verify_key.encode().hex(),
        signature=signature,
        timestamp=timestamp,
    )
    assert result.status == 200
    assert result.body == {"type": 4, "data": {"content": "pong"}}


async def test_http_bad_signature_is_401_and_handler_never_runs() -> None:
    key = SigningKey.generate()
    client = Client(intents=Intents.default())
    ran: list[bool] = []

    @client.command(description="Ping the bot")
    async def ping(interaction: Interaction) -> None:
        ran.append(True)
        await interaction.respond("pong")

    body, _signature, timestamp = signed(
        key, payload(2, {"name": "ping", "type": 1, "options": []})
    )
    result = await client.handle_http_interaction(
        body,
        public_key=key.verify_key.encode().hex(),
        signature="00" * 64,
        timestamp=timestamp,
    )
    assert result.status == 401
    assert result.body is None
    assert ran == []


async def test_http_malformed_body_is_400() -> None:
    key = SigningKey.generate()
    client = Client(intents=Intents.default())
    body = b"not json"
    timestamp = "1700000000"
    signature = key.sign(timestamp.encode() + body).signature.hex()
    result = await client.handle_http_interaction(
        body,
        public_key=key.verify_key.encode().hex(),
        signature=signature,
        timestamp=timestamp,
    )
    assert result.status == 400
    assert result.body is None


async def test_http_unknown_command_is_not_answered_implicitly() -> None:
    key = SigningKey.generate()
    client = Client(intents=Intents.default())
    errors: list[tuple[str, Exception]] = []

    @client.event
    async def on_error(event: str, exc: Exception) -> None:
        errors.append((event, exc))

    body, signature, timestamp = signed(key, payload(2, {"name": "nope", "type": 1, "options": []}))
    result = await client.handle_http_interaction(
        body,
        public_key=key.verify_key.encode().hex(),
        signature=signature,
        timestamp=timestamp,
    )
    assert result.status == 200
    assert result.body is None
    assert [event for event, _ in errors] == ["interaction"]


async def test_http_unknown_command_answered_explicitly_in_on_interaction() -> None:
    key = SigningKey.generate()
    client = Client(intents=Intents.default())
    errors: list[tuple[str, Exception]] = []

    @client.event
    async def on_error(event: str, exc: Exception) -> None:
        errors.append((event, exc))

    @client.event
    async def on_interaction(interaction: Interaction) -> None:
        assert interaction.raw["data"]["name"] == "nope"
        await interaction.respond("handled explicitly")

    body, signature, timestamp = signed(key, payload(2, {"name": "nope", "type": 1, "options": []}))
    result = await client.handle_http_interaction(
        body,
        public_key=key.verify_key.encode().hex(),
        signature=signature,
        timestamp=timestamp,
    )
    assert result.status == 200
    assert result.body == {"type": 4, "data": {"content": "handled explicitly"}}
    assert errors == []


async def test_on_interaction_response_takes_over_routing() -> None:
    key = SigningKey.generate()
    client = Client(intents=Intents.default())
    ran: list[bool] = []

    @client.command(description="Ping the bot")
    async def ping(interaction: Interaction) -> None:
        ran.append(True)
        await interaction.respond("pong")

    @client.event
    async def on_interaction(interaction: Interaction) -> None:
        await interaction.respond("intercepted")

    body, signature, timestamp = signed(key, payload(2, {"name": "ping", "type": 1, "options": []}))
    result = await client.handle_http_interaction(
        body,
        public_key=key.verify_key.encode().hex(),
        signature=signature,
        timestamp=timestamp,
    )
    assert result.body == {"type": 4, "data": {"content": "intercepted"}}
    assert ran == []


async def test_on_interaction_observe_only_still_routes() -> None:
    key = SigningKey.generate()
    client = Client(intents=Intents.default())
    seen: list[str | None] = []

    @client.command(description="Ping the bot")
    async def ping(interaction: Interaction) -> None:
        await interaction.respond("pong")

    @client.event
    async def on_interaction(interaction: Interaction) -> None:
        seen.append(interaction.command_name)

    body, signature, timestamp = signed(key, payload(2, {"name": "ping", "type": 1, "options": []}))
    result = await client.handle_http_interaction(
        body,
        public_key=key.verify_key.encode().hex(),
        signature=signature,
        timestamp=timestamp,
    )
    assert seen == ["ping"]
    assert result.body == {"type": 4, "data": {"content": "pong"}}


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
