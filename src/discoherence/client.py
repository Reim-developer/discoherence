# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Client: gateway events, cache coherence, and REST in one object."""

from __future__ import annotations

import asyncio
import logging
import ssl
from collections.abc import Awaitable, Callable, Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import httpx

from discoherence.app_commands import SlashCommand, slash_command
from discoherence.cache import Cache, CachePolicy
from discoherence.components import ActionRow
from discoherence.flags import Intents
from discoherence.gateway import GatewayClient
from discoherence.interactions import Interaction, InteractionType
from discoherence.models import Application, Channel, Embed, Guild, Json, Message, User
from discoherence.rest import RESTClient
from discoherence.snowflake import Snowflake

type EventHandler = Callable[..., Awaitable[None]]
type InteractionHandler = Callable[[Interaction], Awaitable[None]]

logger = logging.getLogger("discoherence.client")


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
        proxy: str | httpx.Proxy | httpx.URL | None = None,
        trust_env: bool = False,
        verify: bool | str | ssl.SSLContext = True,
    ) -> None:
        self.intents = intents if intents is not None else Intents.default()
        self.cache = Cache(cache_policy)
        self._proxy = proxy
        self._trust_env = trust_env
        self._verify = verify
        self._rest_override = rest
        self.rest: RESTClient | None = rest
        self.user: User | None = None
        self.application_id: Snowflake | None = None
        self._handlers: dict[str, list[EventHandler]] = {}
        self._commands: dict[str, SlashCommand] = {}
        self._component_handlers: dict[str, InteractionHandler] = {}
        self._component_prefixes: list[tuple[str, InteractionHandler]] = []
        self._modal_handlers: dict[str, InteractionHandler] = {}
        self._modal_prefixes: list[tuple[str, InteractionHandler]] = []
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

    def command(
        self, *, name: str | None = None, description: str = "No description."
    ) -> Callable[[Callable[..., Awaitable[None]]], SlashCommand]:
        """Register a slash command from its typed signature.

        The decorated function becomes a ``SlashCommand``; dispatch
        calls it with the ``Interaction`` and one keyword argument per
        declared option present in the payload, so signature defaults
        apply to omitted options.
        """

        def decorator(fn: Callable[..., Awaitable[None]]) -> SlashCommand:
            command = slash_command(name=name, description=description)(fn)
            self.add_command(command)
            return command

        return decorator

    def component(
        self, custom_id: str, *, prefix: bool = False
    ) -> Callable[[InteractionHandler], InteractionHandler]:
        """Register a message-component handler by ``custom_id``.

        Exact match wins; with ``prefix=True`` the handler matches any
        ``custom_id`` starting with the given string, longest prefix
        first, which suits ids carrying a payload suffix.
        """

        def decorator(fn: InteractionHandler) -> InteractionHandler:
            if prefix:
                self._component_prefixes.append((custom_id, fn))
            else:
                self._component_handlers[custom_id] = fn
            return fn

        return decorator

    def modal(
        self, custom_id: str, *, prefix: bool = False
    ) -> Callable[[InteractionHandler], InteractionHandler]:
        """Register a modal-submit handler by ``custom_id``.

        Matching follows the same exact-then-prefix rule as
        ``component``.
        """

        def decorator(fn: InteractionHandler) -> InteractionHandler:
            if prefix:
                self._modal_prefixes.append((custom_id, fn))
            else:
                self._modal_handlers[custom_id] = fn
            return fn

        return decorator

    @property
    def commands(self) -> tuple[SlashCommand, ...]:
        return tuple(self._commands.values())

    async def wait_until_ready(self) -> None:
        await self._ready.wait()

    # -- lifecycle ------------------------------------------------------------
    async def start(self, token: str) -> None:
        if self.rest is None:
            self.rest = RESTClient(
                token, proxy=self._proxy, trust_env=self._trust_env, verify=self._verify
            )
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
            await self._gateway.aclose()
        if self.rest is not None and self._rest_override is None:
            await self.rest.close()

    # -- application commands ---------------------------------------------------
    async def fetch_application(self) -> Application:
        """Fetch the application over REST and record its id."""
        if self.rest is None:
            raise RuntimeError("client is not started")
        application = await self.rest.get_current_application()
        self.application_id = application.id
        return application

    async def sync_commands(self, guild_id: Snowflake | None = None) -> list[Json]:
        """Bulk-overwrite registered commands, globally or in one guild.

        Requires ``application_id``, captured from READY or
        ``fetch_application``; raises ``RuntimeError`` while unknown
        rather than guessing an id.
        """
        if self.rest is None:
            raise RuntimeError("client is not started")
        if self.application_id is None:
            raise RuntimeError(
                "application_id is unknown; wait for READY or call fetch_application() first"
            )
        payload = [command.to_json() for command in self._commands.values()]
        if guild_id is None:
            return await self.rest.bulk_overwrite_global_commands(self.application_id, payload)
        return await self.rest.bulk_overwrite_guild_commands(self.application_id, guild_id, payload)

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

    async def _report_error(self, event: str, exc: Exception) -> None:
        """Route to ``on_error`` when present; never kill the gateway."""
        if self._handlers.get("error"):
            try:
                await self._emit_error(event, exc)
            except Exception:
                logger.exception("on_error handler failed for %s", event)
        else:
            logger.error("unhandled error in %s handler", event, exc_info=exc)

    @staticmethod
    def _lookup_handler(
        exact: dict[str, InteractionHandler],
        prefixes: list[tuple[str, InteractionHandler]],
        custom_id: str | None,
    ) -> InteractionHandler | None:
        if custom_id is None:
            return None
        handler = exact.get(custom_id)
        if handler is not None:
            return handler
        matches = [(len(p), h) for p, h in prefixes if custom_id.startswith(p)]
        if not matches:
            return None
        return max(matches, key=lambda match: match[0])[1]

    async def _dispatch_interaction(self, data: Json) -> None:
        """Route one INTERACTION_CREATE payload.

        Ping is answered with pong. Application commands invoke the
        registered callback; components and modal submits invoke their
        registered handler. An unknown command, component, or modal
        receives an ephemeral "unknown" response so the user is never
        left with a hanging interaction. Autocomplete interactions are
        delivered raw to ``on_interaction`` only. Handler errors route
        to ``on_error`` and never kill the gateway.
        """
        try:
            await self._emit("interaction", data)
        except Exception as exc:
            await self._report_error("interaction", exc)
        try:
            interaction = Interaction.from_json(data, rest=self.rest)
            if self.application_id is None:
                self.application_id = interaction.application_id
            match interaction.type:
                case InteractionType.PING:
                    await interaction.pong()
                case InteractionType.APPLICATION_COMMAND:
                    await self._dispatch_command(interaction)
                case InteractionType.MESSAGE_COMPONENT:
                    handler = self._lookup_handler(
                        self._component_handlers,
                        self._component_prefixes,
                        interaction.custom_id,
                    )
                    if handler is None:
                        await interaction.respond("Unknown component.", ephemeral=True)
                    else:
                        await handler(interaction)
                case InteractionType.MODAL_SUBMIT:
                    handler = self._lookup_handler(
                        self._modal_handlers, self._modal_prefixes, interaction.custom_id
                    )
                    if handler is None:
                        await interaction.respond("Unknown modal.", ephemeral=True)
                    else:
                        await handler(interaction)
                case _:
                    logger.debug("interaction type %s delivered raw only", interaction.type)
        except Exception as exc:
            await self._report_error("interaction", exc)

    async def _dispatch_command(self, interaction: Interaction) -> None:
        command = None
        if interaction.command_name is not None and interaction.subcommand is not None:
            command = self._commands.get(f"{interaction.command_name} {interaction.subcommand}")
        if command is None and interaction.command_name is not None:
            command = self._commands.get(interaction.command_name)
        if command is None:
            await interaction.respond("Unknown command.", ephemeral=True)
            return
        kwargs: dict[str, Any] = dict(command.defaults)
        for option in command.options:
            if option.name in interaction.options:
                kwargs[option.name] = interaction.options[option.name]
        await command.callback(interaction, **kwargs)

    async def handle_dispatch(self, event: str, data: Json) -> None:
        """Dispatch one gateway event; failures route to ``on_error``.

        A malformed payload or a handler failure is reported under
        the lowercased event name and never propagates into the
        gateway loop, where it would force a reconnect and replay.
        """
        try:
            await self._handle_dispatch(event, data)
        except Exception as exc:
            await self._report_error(event.lower(), exc)

    async def _handle_dispatch(self, event: str, data: Json) -> None:
        match event:
            case "READY":
                self.user = User.from_json(data["user"])
                application: Any = data.get("application")
                if isinstance(application, dict) and "id" in application:
                    self.application_id = Snowflake.parse(application["id"])  # pyright: ignore[reportUnknownArgumentType]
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
                await self._dispatch_interaction(data)
            case _:
                await self._emit("raw_event", event, data)

    # -- convenience ----------------------------------------------------------
    def get_channel(self, channel_id: Snowflake) -> Channel | None:
        return self.cache.channels.get_or_none(channel_id)

    def get_guild(self, guild_id: Snowflake) -> Guild | None:
        return self.cache.guilds.get_or_none(guild_id)

    def get_user(self, user_id: Snowflake) -> User | None:
        return self.cache.users.get_or_none(user_id)

    async def send_message(
        self,
        channel_id: Snowflake,
        content: str,
        *,
        embeds: list[Embed] | None = None,
        components: Sequence[ActionRow] | None = None,
    ) -> Message:
        if self.rest is None:
            raise RuntimeError("client is not started")
        return await self.rest.send_message(
            channel_id, content, embeds=embeds, components=components
        )
