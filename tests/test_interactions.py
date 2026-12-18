# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Interaction parsing, response guard, and REST route tests."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from discoherence import (
    ActionRow,
    AlreadyRespondedError,
    Button,
    Embed,
    Interaction,
    InteractionResponse,
    InteractionType,
    Modal,
    RESTClient,
    Snowflake,
    TextInput,
)

MESSAGE_JSON: dict[str, Any] = {
    "id": "999",
    "channel_id": "123",
    "author": {"id": "1", "username": "bot", "discriminator": "0"},
    "content": "hi",
    "timestamp": "2026-12-18T00:00:00+00:00",
}


def command_payload() -> dict[str, Any]:
    return {
        "id": "100",
        "type": 2,
        "token": "tok",
        "application_id": "42",
        "guild_id": "7",
        "channel_id": "8",
        "member": {
            "user": {"id": "9", "username": "u", "discriminator": "0"},
            "roles": ["11"],
        },
        "data": {
            "name": "admin",
            "options": [
                {
                    "name": "user",
                    "type": 2,
                    "options": [
                        {
                            "name": "ban",
                            "type": 1,
                            "options": [
                                {"name": "target", "type": 6, "value": "55"},
                                {"name": "days", "type": 4, "value": 3},
                                {"name": "reason", "type": 3, "value": "spam"},
                                {"name": "notify", "type": 5, "value": True},
                                {"name": "weight", "type": 10, "value": 1.5},
                            ],
                        }
                    ],
                }
            ],
        },
    }


def test_command_interaction_parsing_typed_options() -> None:
    interaction = Interaction.from_json(command_payload())
    assert interaction.type is InteractionType.APPLICATION_COMMAND
    assert interaction.id == Snowflake(100)
    assert interaction.application_id == Snowflake(42)
    assert interaction.guild_id == Snowflake(7)
    assert interaction.channel_id == Snowflake(8)
    assert interaction.user is not None
    assert interaction.user.username == "u"
    assert interaction.member is not None
    assert interaction.command_name == "admin"
    assert interaction.subcommand_group == "user"
    assert interaction.subcommand == "ban"
    assert interaction.options == {
        "target": Snowflake(55),
        "days": 3,
        "reason": "spam",
        "notify": True,
        "weight": 1.5,
    }


def test_component_and_modal_parsing() -> None:
    component = Interaction.from_json(
        {
            "id": "1",
            "type": 3,
            "token": "t",
            "application_id": "42",
            "user": {"id": "9", "username": "u", "discriminator": "0"},
            "data": {"custom_id": "pick", "component_type": 3, "values": ["a", "b"]},
        }
    )
    assert component.custom_id == "pick"
    assert component.component_type == 3
    assert component.values == ("a", "b")
    assert component.guild_id is None
    modal = Interaction.from_json(
        {
            "id": "2",
            "type": 5,
            "token": "t",
            "application_id": "42",
            "data": {
                "custom_id": "feedback",
                "components": [
                    {"type": 1, "components": [{"type": 4, "custom_id": "name", "value": "Reim"}]},
                    {"type": 1, "components": [{"type": 4, "custom_id": "body", "value": "hi"}]},
                ],
            },
        }
    )
    assert modal.custom_id == "feedback"
    assert modal.fields == {"name": "Reim", "body": "hi"}
    ping = Interaction.from_json(
        {"id": "3", "type": 1, "token": "t", "application_id": "42"}
    )
    assert ping.type is InteractionType.PING
    assert ping.data == {}


def test_response_builders() -> None:
    assert InteractionResponse.pong() == {"type": 1}
    message = InteractionResponse.channel_message(
        "hi",
        embeds=[Embed(title="t")],
        components=[ActionRow(Button(label="a", custom_id="a"))],
        ephemeral=True,
    )
    assert message["type"] == 4
    assert message["data"]["flags"] == 64
    assert message["data"]["components"][0]["components"][0]["custom_id"] == "a"
    assert InteractionResponse.deferred(ephemeral=True) == {"type": 5, "data": {"flags": 64}}
    assert InteractionResponse.deferred_update() == {"type": 6}
    assert InteractionResponse.update_message("new") == {
        "type": 7,
        "data": {"content": "new"},
    }
    modal = InteractionResponse.modal(
        Modal(custom_id="m", title="M", components=[TextInput(custom_id="t", label="T")])
    )
    assert modal["type"] == 9
    assert modal["data"]["title"] == "M"
    with pytest.raises(ValueError, match="2000"):
        InteractionResponse.channel_message("x" * 2001)


def recording_rest(
    calls: list[tuple[str, str, Any]],
) -> RESTClient:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        calls.append((request.method, request.url.path, body))
        if request.url.path.endswith("/commands"):
            return httpx.Response(200, json=body)
        if request.url.path == "/api/v10/applications/@me":
            return httpx.Response(
                200, json={"id": "42", "name": "bot", "bot_public": True}
            )
        if "/webhooks/" in request.url.path or request.url.path.endswith("/messages"):
            return httpx.Response(200, json=MESSAGE_JSON)
        return httpx.Response(204)

    return RESTClient("token", transport=httpx.MockTransport(handler))


async def test_respond_guard_followup_and_edit() -> None:
    calls: list[tuple[str, str, Any]] = []
    rest = recording_rest(calls)
    interaction = Interaction.from_json(command_payload(), rest=rest)
    with pytest.raises(AlreadyRespondedError, match="before the initial"):
        await interaction.followup("too soon")
    await interaction.defer(ephemeral=True)
    assert interaction.responded
    with pytest.raises(AlreadyRespondedError, match="already received"):
        await interaction.respond("again")
    followup = await interaction.followup("done", ephemeral=True)
    assert followup.content == "hi"
    edited = await interaction.edit_original("final")
    assert edited.id == Snowflake(999)
    assert calls == [
        ("POST", "/api/v10/interactions/100/tok/callback", {"type": 5, "data": {"flags": 64}}),
        ("POST", "/api/v10/webhooks/42/tok", {"content": "done", "flags": 64}),
        (
            "PATCH",
            "/api/v10/webhooks/42/tok/messages/@original",
            {"content": "final"},
        ),
    ]
    await rest.close()


async def test_respond_without_rest_is_clear_error() -> None:
    interaction = Interaction.from_json(command_payload())
    with pytest.raises(RuntimeError, match="no REST client"):
        await interaction.respond("hi")
    assert not interaction.responded


async def test_rest_application_and_bulk_overwrite_routes() -> None:
    calls: list[tuple[str, str, Any]] = []
    rest = recording_rest(calls)
    application = await rest.get_current_application()
    assert application.id == Snowflake(42)
    assert application.bot_public
    commands: list[dict[str, Any]] = [
        {"name": "ping", "description": "Ping", "type": 1, "options": []}
    ]
    assert await rest.bulk_overwrite_global_commands(Snowflake(42), commands) == commands
    assert (
        await rest.bulk_overwrite_guild_commands(Snowflake(42), Snowflake(7), commands)
        == commands
    )
    assert calls[1] == ("PUT", "/api/v10/applications/42/commands", commands)
    assert calls[2] == ("PUT", "/api/v10/applications/42/guilds/7/commands", commands)
    await rest.close()


async def test_rest_send_message_with_components() -> None:
    calls: list[tuple[str, str, Any]] = []
    rest = recording_rest(calls)
    await rest.send_message(
        Snowflake(123),
        "pick",
        components=[ActionRow(Button(label="Yes", custom_id="yes"))],
    )
    method, path, body = calls[0]
    assert (method, path) == ("POST", "/api/v10/channels/123/messages")
    assert body["components"] == [
        {
            "type": 1,
            "components": [{"type": 2, "style": 1, "label": "Yes", "custom_id": "yes"}],
        }
    ]
    with pytest.raises(ValueError, match="at most 5"):
        await rest.send_message(
            Snowflake(123),
            "x",
            components=[ActionRow(Button(label="a", custom_id="a"))] * 6,
        )
    await rest.close()
