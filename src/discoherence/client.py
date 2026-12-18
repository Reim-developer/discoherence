# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Client: gateway events, cache coherence, and REST in one object."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from discoherence.app_commands import SlashCommand
from discoherence.cache import Cache, CachePolicy
from discoherence.flags import Intents
from discoherence.gateway import GatewayClient
from discoherence.models import Channel, Guild, Json, Message, User
from discoherence.rest import RESTClient
from discoherence.snowflake import Snowflake

type EventHandler = Callable[..., Awaitable[None]]


class Client:
    """A Discord bot client.

    Familiar shape, stricter contract: caches are bounded, handlers
    receive typed models, unknown gateway events are delivered raw to
    ``on_raw_event`` instead of being dropped, and a handler exception
    is reported to ``on_error`` without killing the gateway loop.
    """

    def __init__(
        self,
        *,
        intents: Intents | None = None,
        cache_policy: CachePolicy | None = None,
        rest: RESTClient | None = None,
    ) -> None:
        self.intents = intents if intents is not None else Intents.default()
        self.cache = Cache(cache_policy)
        self._rest_override = rest
        self.rest: RESTClient | None = rest
        self.user: User | None = None
        self._handlers: dict[str, list[EventHandler]] = {}
        self._commands: dict[str, SlashCommand] = {}
        self._gateway: GatewayClient | None = None
        self._ready = asyncio.Event()

    # -- registration ---------------------------------------------------------
    def event(self, fn: EventHandler) -> EventHandler:
        """Register ``on_<name>`` coroutine as an event handler."""
        name = fn.__name__
        if not name.startswith("on_"):
            raise ValueError(f"event handler must be named on_<event>, got {name!r}")
        self._handlers.setdefault(name[3:], []).append(fn)
        return fn

    def add_command(self, command: SlashCommand) -> None:
        self._commands[command.name] = command

    @property
    def commands(self) -> tuple[SlashCommand, ...]:
        return tuple(self._commands.values())

    async def wait_until_ready(self) -> None:
        await self._ready.wait()

    # -- lifecycle ------------------------------------------------------------
    async def start(self, token: str) -> None:
        if self.rest is None:
            self.rest = RESTClient(token)
        gateway_info = await self.rest.get_gateway_bot()
        self._gateway = GatewayClient(
            token=token, intents=self.intents, on_dispatch=self.handle_dispatch
        )
        await self._gateway.run(str(gateway_info["url"]))

    def run(self, token: str) -> None:
        """Blocking entry point, like ``discord.py``."""
        asyncio.run(self.start(token))

    async def close(self) -> None:
        if self._gateway is not None:
            self._gateway.close()
        if self.rest is not None and self._rest_override is None:
            await self.rest.close()

    # -- dispatch -------------------------------------------------------------
    async def _emit(self, name: str, *args: Any) -> None:
        for handler in self._handlers.get(name, []):
            try:
                await handler(*args)
            except Exception as exc:
                await self._emit_error(name, exc)

    async def _emit_error(self, event: str, exc: Exception) -> None:
        handlers = self._handlers.get("error", [])
        if not handlers:
            raise exc
        for handler in handlers:
            await handler(event, exc)

    async def handle_dispatch(self, event: str, data: Json) -> None:
        match event:
            case "READY":
                self.user = User.from_json(data["user"])
                for guild_raw in data.get("guilds", []):
                    guild = Guild.from_json(guild_raw)
                    self.cache.guilds.put(guild.id, guild)
                self._ready.set()
                await self._emit("ready")
            case "MESSAGE_CREATE":
                message = Message.from_json(data)
                self.cache.messages.put(message.id, message)
                self.cache.users.put(message.author.id, message.author)
                await self._emit("message", message)
            case "MESSAGE_UPDATE":
                if "author" in data and "content" in data:
                    message = Message.from_json(data)
                    self.cache.messages.put(message.id, message)
                    await self._emit("message_edit", message)
                else:
                    await self._emit("raw_event", event, data)
            case "MESSAGE_DELETE":
                self.cache.messages.discard(Snowflake.parse(data["id"]))
                await self._emit("message_delete", Snowflake.parse(data["id"]))
            case "CHANNEL_CREATE" | "CHANNEL_UPDATE":
                channel = Channel.from_json(data)
                self.cache.channels.put(channel.id, channel)
                await self._emit(
                    "channel_create" if event == "CHANNEL_CREATE" else "channel_update",
                    channel,
                )
            case "CHANNEL_DELETE":
                channel = Channel.from_json(data)
                self.cache.channels.discard(channel.id)
                await self._emit("channel_delete", channel)
            case "GUILD_CREATE" | "GUILD_UPDATE":
                guild = Guild.from_json(data)
                self.cache.guilds.put(guild.id, guild)
                for channel_raw in data.get("channels", []):
                    channel = Channel.from_json({**channel_raw, "guild_id": str(guild.id)})
                    self.cache.channels.put(channel.id, channel)
                await self._emit("guild_join" if event == "GUILD_CREATE" else "guild_update", guild)
            case "GUILD_DELETE":
                guild_id = Snowflake.parse(data["id"])
                if data.get("unavailable"):
                    await self._emit("guild_unavailable", guild_id)
                else:
                    self.cache.guilds.discard(guild_id)
                    await self._emit("guild_remove", guild_id)
            case "INTERACTION_CREATE":
                await self._emit("interaction", data)
            case _:
                await self._emit("raw_event", event, data)

    # -- convenience ----------------------------------------------------------
    def get_channel(self, channel_id: Snowflake) -> Channel | None:
        return self.cache.channels.get_or_none(channel_id)

    def get_guild(self, guild_id: Snowflake) -> Guild | None:
        return self.cache.guilds.get_or_none(guild_id)

    def get_user(self, user_id: Snowflake) -> User | None:
        return self.cache.users.get_or_none(user_id)

    async def send_message(self, channel_id: Snowflake, content: str) -> Message:
        if self.rest is None:
            raise RuntimeError("client is not started")
        return await self.rest.send_message(channel_id, content)
