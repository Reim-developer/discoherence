# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Coverage for routes, prefix, autocomplete, context menu, voice, V2."""

from __future__ import annotations

import struct
from typing import Any

import httpx
import pytest

from discoherence import (
    ROUTES,
    Choice,
    ChoiceOption,
    Client,
    CommandType,
    Container,
    File,
    GatewayEvent,
    Intents,
    Label,
    Modal,
    Poll,
    PollAnswer,
    RadioGroup,
    RESTClient,
    TextDisplay,
    UserSelect,
    route,
)
from discoherence.gateway import IdentifyLimiter, shard_for_guild
from discoherence.models import Message
from discoherence.prefix import Rest
from discoherence.voice import RtpSender, parse_ip_discovery, parse_voice_binary


def test_route_registry_covers_official_operations() -> None:
    assert len(ROUTES) == 250
    assert len({item.operation_id for item in ROUTES}) == 250
    assert route("get_my_application").path == "/applications/@me"
    rendered = route("create_message").render(channel_id=123)
    assert rendered == "/channels/123/messages"
    with pytest.raises(ValueError, match="missing"):
        route("create_message").render()
    with pytest.raises(ValueError, match="extra"):
        route("get_my_application").render(extra=1)


def test_gateway_event_registry() -> None:
    assert len(GatewayEvent) == 82
    assert GatewayEvent.MESSAGE_POLL_VOTE_ADD.handler_name == "message_poll_vote_add"


async def test_rest_call_multipart_and_reason() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["reason"] = request.headers.get("x-audit-log-reason")
        seen["body"] = request.content
        return httpx.Response(200, json={"id": "1"})

    rest = RESTClient("token", transport=httpx.MockTransport(handler))
    await rest.call(
        "create_message",
        path_params={"channel_id": 9},
        json={"content": "hi"},
        files=[File("a.txt", b"hello", "text/plain")],
        reason="test",
    )
    assert seen["path"] == "/api/v10/channels/9/messages"
    assert seen["reason"] == "test"
    assert b"payload_json" in seen["body"]
    assert b"files[0]" in seen["body"]
    with pytest.raises(ValueError, match="unknown query"):
        await rest.call("get_my_application", params={"nope": 1})


def test_entity_select_and_v2_and_poll() -> None:
    select = UserSelect(custom_id="pick", min_values=0, max_values=3)
    assert select.to_json()["type"] == 5
    container = Container(TextDisplay("hello"), accent_color=0xFF0000)
    assert container.to_json()["type"] == 17
    poll = Poll("Q?", PollAnswer("yes"), PollAnswer("no"))
    assert poll.to_json()["answers"][0]["poll_media"]["text"] == "yes"
    modal = Modal(
        "m",
        "Title",
        [Label("Pick", RadioGroup("r", ChoiceOption("a", "A"), ChoiceOption("b", "B")))],
    )
    assert modal.to_json()["components"][0]["type"] == 18


async def test_prefix_autocomplete_context_menu_dispatch() -> None:
    client = Client(intents=Intents.all(), command_prefix="!")
    seen: dict[str, Any] = {}

    @client.prefix_command(aliases=("e",))
    async def echo(message: Message, count: int, rest: Rest) -> None:
        seen["prefix"] = (count, rest)

    message = Message.from_json(
        {
            "id": "1",
            "channel_id": "2",
            "author": {"id": "3", "username": "u"},
            "content": '!e 3 hello "wide world"',
            "timestamp": "2026-12-18T00:00:00Z",
        }
    )
    await client.handle_dispatch("MESSAGE_CREATE", message.raw)
    assert seen["prefix"] == (3, 'hello "wide world"')

    @client.command(
        name="fruit",
        description="Pick",
        descriptions={"name": "Fruit name"},
        autocomplete=("name",),
    )
    async def fruit(interaction: Any, name: str) -> None:
        seen["fruit"] = name

    @client.autocomplete("fruit")
    async def fruit_complete(interaction: Any) -> list[Choice]:
        return [Choice("apple", "apple")]

    @client.context_menu(name="Inspect", kind=CommandType.USER)
    async def inspect(interaction: Any) -> None:
        seen["target"] = interaction.target_user.username

    assert {command.name for command in client.commands} == {"fruit", "Inspect"}
    assert client.commands[0].to_json()["options"][0]["autocomplete"] is True
    assert client.commands[1].to_json() == {"name": "Inspect", "type": 2}


def test_sharding_and_identify_limiter() -> None:
    assert shard_for_guild(1483763867866628208, 4) == (1483763867866628208 >> 22) % 4
    limiter = IdentifyLimiter(2, interval=5.0, clock=lambda: 100.0)
    assert limiter.max_concurrency == 2


async def test_identify_limiter_waits_per_bucket() -> None:
    now = [0.0]
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = IdentifyLimiter(1, interval=5.0, clock=lambda: now[0], sleep=fake_sleep)
    await limiter.acquire(0)
    await limiter.acquire(1)
    assert sleeps == [5.0]


def test_voice_wire_helpers() -> None:
    sequence, opcode, payload = parse_voice_binary(struct.pack(">HB", 7, 25) + b"abc")
    assert (sequence, int(opcode), payload) == (7, 25, b"abc")
    discovery = (
        struct.pack(">HHI", 2, 70, 42) + b"1.2.3.4\x00" + bytes(56) + struct.pack(">H", 5000)
    )
    assert parse_ip_discovery(discovery) == ("1.2.3.4", 5000)
    sender = RtpSender(ssrc=42, secret_key=bytes(32))
    packet = sender.packet(b"\xf8\xff\xfe")
    assert packet[0] == 0x80
    assert len(packet) > 12 + 3
