# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Explicit API contract: no implicit stripping or invented responses."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from discoherence import Client, FileUpload, Intents, Interaction, Message, RESTClient, Snowflake
from discoherence.app_commands import slash_command
from discoherence.gateway import identify_payload
from discoherence.prefix import CommandError, Rest, prefix_command


def message(content: str) -> Message:
    return Message.from_json(
        {
            "id": "1",
            "channel_id": "2",
            "author": {"id": "3", "username": "u"},
            "content": content,
            "timestamp": "2026-12-18T00:00:00Z",
        }
    )


async def test_prefix_matching_does_not_strip_after_prefix() -> None:
    client = Client(intents=Intents.all(), command_prefix="!")
    seen: list[str] = []

    @client.prefix_command()
    async def echo(message: Message, text: Rest) -> None:
        seen.append(text)

    await client.handle_dispatch("MESSAGE_CREATE", message("! echo hello").raw)
    await client.handle_dispatch("MESSAGE_CREATE", message("!echo hello  ").raw)
    assert seen == ["hello  "]


async def test_rest_preserves_spacing_after_consumed_argument() -> None:
    client = Client(intents=Intents.all(), command_prefix="!")
    seen: list[tuple[int, str]] = []

    @client.prefix_command()
    async def echo(message: Message, count: int, text: Rest) -> None:
        seen.append((count, text))

    await client.handle_dispatch("MESSAGE_CREATE", message("!echo 3  hello  ").raw)
    assert seen == [(3, " hello  ")]


async def test_rest_parameter_name_alone_has_no_magic() -> None:
    seen: list[str] = []

    @prefix_command()
    async def echo(message: Message, rest: str) -> None:
        seen.append(rest)

    with pytest.raises(CommandError, match="too many arguments"):
        await echo.invoke(message("!echo hello world"), "hello world")
    assert seen == []


async def test_prefix_bool_accepts_only_true_and_false() -> None:
    seen: list[bool] = []

    @prefix_command()
    async def toggle(message: Message, enabled: bool) -> None:
        seen.append(enabled)

    await toggle.invoke(message("!toggle true"), "true")
    with pytest.raises(CommandError, match="invalid value"):
        await toggle.invoke(message("!toggle yes"), "yes")
    assert seen == [True]


def test_token_must_be_raw_and_unpadded() -> None:
    assert identify_payload("token", Intents.GUILDS)["d"]["token"] == "token"
    for token in ("Bot token", " token", "token ", "bot token"):
        with pytest.raises(ValueError, match="raw bot token"):
            identify_payload(token, Intents.GUILDS)
    with pytest.raises(ValueError, match="raw bot token"):
        RESTClient("Bot token")


def test_client_requires_explicit_intents() -> None:
    with pytest.raises(TypeError, match="intents"):
        Client()  # type: ignore[call-arg]


def test_slash_descriptions_are_explicit() -> None:
    with pytest.raises(TypeError, match="description"):
        slash_command()  # type: ignore[call-arg]

    with pytest.raises(ValueError, match=r"option description.*sides"):

        @slash_command(description="Roll dice")
        async def roll(interaction: Interaction, sides: int) -> None:
            return None

    @slash_command(description="Roll dice", descriptions={"sides": "Number of sides"})
    async def described(interaction: Interaction, sides: int) -> None:
        return None

    assert described.to_json()["options"][0]["description"] == "Number of sides"


def test_file_upload_types_are_not_lowercased() -> None:
    assert FileUpload("upload", file_types=("png",)).to_json()["file_types"] == ["png"]
    with pytest.raises(ValueError, match="lowercase"):
        FileUpload("upload", file_types=("PNG",))


async def test_unknown_interaction_is_not_answered_implicitly() -> None:
    calls: list[tuple[str, str, Any]] = []
    errors: list[tuple[str, Exception]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        calls.append((request.method, request.url.path, body))
        return httpx.Response(204)

    client = Client(
        intents=Intents.default(),
        rest=RESTClient("token", transport=httpx.MockTransport(handler)),
    )

    @client.event
    async def on_error(event: str, exc: Exception) -> None:
        errors.append((event, exc))

    await client.handle_dispatch(
        "INTERACTION_CREATE",
        {
            "id": "100",
            "type": 2,
            "token": "tok",
            "application_id": "42",
            "guild_id": "7",
            "channel_id": "8",
            "user": {"id": "9", "username": "u", "discriminator": "0"},
            "data": {"name": "nope", "options": []},
        },
    )
    assert calls == []
    assert errors[0][0] == "interaction"
    assert "unknown command" in str(errors[0][1])


async def test_snowflake_option_is_not_replaced_by_resolved_entity() -> None:
    seen: list[Any] = []
    client = Client(intents=Intents.default())

    @client.command(description="Inspect", descriptions={"target": "Target user"})
    async def inspect(interaction: Interaction, target: Snowflake) -> None:
        seen.append(target)

    await client.handle_dispatch(
        "INTERACTION_CREATE",
        {
            "id": "100",
            "type": 2,
            "token": "tok",
            "application_id": "42",
            "guild_id": "7",
            "channel_id": "8",
            "user": {"id": "9", "username": "u", "discriminator": "0"},
            "data": {
                "name": "inspect",
                "options": [{"name": "target", "type": 9, "value": "9"}],
                "resolved": {"users": {"9": {"id": "9", "username": "u", "discriminator": "0"}}},
            },
        },
    )
    assert seen == [Snowflake(9)]
