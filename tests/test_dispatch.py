# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Client interaction dispatch, registration, and sync tests."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from discoherence import Client, Intents, Interaction, RESTClient, Snowflake


def make_client(calls: list[tuple[str, str, Any]]) -> Client:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        calls.append((request.method, request.url.path, body))
        if request.url.path.endswith("/commands"):
            return httpx.Response(200, json=body)
        return httpx.Response(204)

    return Client(
        intents=Intents.default(),
        rest=RESTClient("token", transport=httpx.MockTransport(handler)),
    )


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


async def test_ready_captures_application_id() -> None:
    client = make_client([])
    await client.handle_dispatch(
        "READY",
        {
            "user": {"id": "1", "username": "bot", "discriminator": "0"},
            "application": {"id": "42", "flags": 0},
            "guilds": [],
        },
    )
    assert client.application_id == Snowflake(42)


async def test_ping_answered_with_pong_and_raw_emitted() -> None:
    calls: list[tuple[str, str, Any]] = []
    client = make_client(calls)
    seen: list[Interaction] = []

    @client.event
    async def on_interaction(interaction: Interaction) -> None:
        seen.append(interaction)

    await client.handle_dispatch("INTERACTION_CREATE", payload(1))
    assert seen[0].raw["type"] == 1
    assert calls == [("POST", "/api/v10/interactions/100/tok/callback", {"type": 1})]
    assert client.application_id == Snowflake(42)


async def test_command_dispatch_typed_kwargs_and_defaults() -> None:
    calls: list[tuple[str, str, Any]] = []
    client = make_client(calls)
    seen: list[tuple[int, str]] = []

    @client.command(
        description="Roll dice",
        descriptions={"sides": "Number of sides", "label": "Result label"},
    )
    async def roll(interaction: Interaction, sides: int, label: str = "roll") -> None:
        seen.append((sides, label))
        await interaction.respond(f"{label}: {sides}")

    await client.handle_dispatch(
        "INTERACTION_CREATE",
        payload(2, {"name": "roll", "options": [{"name": "sides", "type": 4, "value": 20}]}),
    )
    assert seen == [(20, "roll")]
    assert calls[0][2] == {"type": 4, "data": {"content": "roll: 20"}}
    assert client.commands[0].name == "roll"


async def test_unknown_command_is_reported_not_answered() -> None:
    calls: list[tuple[str, str, Any]] = []
    client = make_client(calls)
    errors: list[str] = []

    @client.event
    async def on_error(event: str, exc: Exception) -> None:
        errors.append(f"{event}:{exc}")

    await client.handle_dispatch("INTERACTION_CREATE", payload(2, {"name": "nope", "options": []}))
    assert calls == []
    assert errors == ["interaction:unknown command: nope"]


async def test_component_exact_and_prefix_handlers() -> None:
    calls: list[tuple[str, str, Any]] = []
    client = make_client(calls)
    seen: list[str] = []

    @client.component("confirm")
    async def on_confirm(interaction: Interaction) -> None:
        seen.append("exact")
        await interaction.update_message("confirmed")

    @client.component("item:", prefix=True)
    async def on_item(interaction: Interaction) -> None:
        seen.append(str(interaction.custom_id))
        await interaction.respond("item", ephemeral=True)

    await client.handle_dispatch(
        "INTERACTION_CREATE", payload(3, {"custom_id": "confirm", "component_type": 2})
    )
    await client.handle_dispatch(
        "INTERACTION_CREATE",
        payload(3, {"custom_id": "item:123", "component_type": 2}),
    )
    await client.handle_dispatch(
        "INTERACTION_CREATE", payload(3, {"custom_id": "other", "component_type": 2})
    )
    assert seen == ["exact", "item:123"]
    assert calls[0][2] == {"type": 7, "data": {"content": "confirmed"}}
    assert len(calls) == 2  # unknown component is reported, not answered


async def test_modal_submit_handler() -> None:
    calls: list[tuple[str, str, Any]] = []
    client = make_client(calls)

    @client.modal("feedback")
    async def on_feedback(interaction: Interaction) -> None:
        await interaction.respond(f"thanks {interaction.fields['name']}", ephemeral=True)

    await client.handle_dispatch(
        "INTERACTION_CREATE",
        payload(
            5,
            {
                "custom_id": "feedback",
                "components": [
                    {"type": 1, "components": [{"type": 4, "custom_id": "name", "value": "Reim"}]}
                ],
            },
        ),
    )
    assert calls[0][2]["data"]["content"] == "thanks Reim"


async def test_handler_error_routes_to_on_error_not_fatal() -> None:
    calls: list[tuple[str, str, Any]] = []
    client = make_client(calls)
    errors: list[str] = []

    @client.command(description="Boom")
    async def boom(interaction: Interaction) -> None:
        raise RuntimeError("kaboom")

    @client.event
    async def on_error(event: str, exc: Exception) -> None:
        errors.append(f"{event}:{exc}")

    await client.handle_dispatch("INTERACTION_CREATE", payload(2, {"name": "boom", "options": []}))
    assert errors == ["interaction:kaboom"]


async def test_handler_error_without_on_error_does_not_raise() -> None:
    client = make_client([])

    @client.command(description="Boom")
    async def boom(interaction: Interaction) -> None:
        raise RuntimeError("kaboom")

    await client.handle_dispatch("INTERACTION_CREATE", payload(2, {"name": "boom", "options": []}))


async def test_sync_commands_global_guild_and_unknown_application() -> None:
    calls: list[tuple[str, str, Any]] = []
    client = make_client(calls)

    @client.command(description="Ping")
    async def ping(interaction: Interaction) -> None:
        await interaction.respond("pong")

    with pytest.raises(RuntimeError, match="application_id is unknown"):
        await client.sync_commands()
    client.application_id = Snowflake(42)
    synced = await client.sync_commands()
    assert synced[0]["name"] == "ping"
    await client.sync_commands(guild_id=Snowflake(7))
    assert calls[0][0:2] == ("PUT", "/api/v10/applications/42/commands")
    assert calls[1][0:2] == ("PUT", "/api/v10/applications/42/guilds/7/commands")
    assert calls[0][2][0]["description"] == "Ping"
