# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Client: gateway events, cache coherence, and REST in one object."""

from __future__ import annotations

import asyncio
import json
import logging
import ssl
from collections.abc import Awaitable, Callable, Sequence
from typing import TYPE_CHECKING, Any, Literal, cast

if TYPE_CHECKING:
    import httpx

from discoherence.app_commands import (
    Choice,
    CommandType,
    SlashCommand,
    context_menu_command,
    slash_command,
)
from discoherence.cache import DEFAULT_CACHE_POLICY, Cache, CachePolicy
from discoherence.components import ActionRow
from discoherence.events import GatewayPayload
from discoherence.flags import Intents
from discoherence.gateway import GatewayClient, IdentifyLimiter, Opcode, shard_for_guild
from discoherence.http_interactions import HttpInteractionResult, verify_interaction_signature
from discoherence.interactions import Interaction, InteractionType
from discoherence.models import (
    Application,
    Channel,
    Embed,
    Guild,
    Json,
    Member,
    Message,
    Role,
    User,
)
from discoherence.prefix import CommandError, PrefixCommand, prefix_command
from discoherence.rest import RESTClient
from discoherence.snowflake import Snowflake
from discoherence.voice import VoiceClient, VoiceServer, VoiceState

type EventHandler = Callable[..., Awaitable[None]]
type InteractionHandler = Callable[[Interaction], Awaitable[None]]

logger = logging.getLogger("discoherence.client")


class Client:
    """A Discord bot client.

    Familiar shape, stricter contract: caches are bounded, handlers
    receive typed models, unknown gateway events are delivered raw to
    ``on_raw_event`` instead of being dropped, and a handler exception
    is reported to ``on_error`` without killing the gateway loop.
    ``intents`` is required; nothing user-facing is invented or
    stripped on the caller's behalf.
    """

    def __init__(
        self,
        *,
        intents: Intents,
        cache_policy: CachePolicy = DEFAULT_CACHE_POLICY,
        rest: RESTClient | None = None,
        proxy: str | httpx.Proxy | httpx.URL | None = None,
        trust_env: bool = False,
        verify: bool | str | ssl.SSLContext = True,
        command_prefix: str | Sequence[str] | Callable[[Message], str | None] | None = None,
        shard_count: int | Literal["recommended"] = 1,
        shard_ids: Sequence[int] | None = None,
    ) -> None:
        if isinstance(command_prefix, str) and not command_prefix:
            raise ValueError("command_prefix must not be empty")
        if (
            command_prefix is not None
            and not callable(command_prefix)
            and not isinstance(command_prefix, str)
            and (not command_prefix or any(not item for item in command_prefix))
        ):
            raise ValueError("command_prefix entries must not be empty")
        if isinstance(shard_count, int) and shard_count < 1:
            raise ValueError("shard_count must be at least 1")
        self.intents = intents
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
        self._gateways: dict[int, GatewayClient] = {}
        self._ready = asyncio.Event()
        self.command_prefix = command_prefix
        self.shard_count: int | Literal["recommended"] = shard_count
        self.shard_ids = tuple(shard_ids) if shard_ids is not None else None
        self._prefix_commands: dict[str, PrefixCommand] = {}
        self._autocomplete_handlers: dict[str, Callable[..., Awaitable[Any]]] = {}
        self._voice_states: dict[tuple[Snowflake, Snowflake], VoiceState] = {}
        self._voice_servers: dict[Snowflake, VoiceServer] = {}
        self._voice_waiters: dict[Snowflake, asyncio.Future[tuple[VoiceState, VoiceServer]]] = {}
        self._voice_clients: dict[Snowflake, VoiceClient] = {}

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
        self,
        *,
        name: str | None = None,
        description: str,
        descriptions: dict[str, str] | None = None,
        autocomplete: tuple[str, ...] = (),
        choices: dict[str, tuple[Choice, ...]] | None = None,
        nsfw: bool = False,
    ) -> Callable[[Callable[..., Awaitable[None]]], SlashCommand]:
        """Register a slash command from its typed signature.

        The decorated function becomes a ``SlashCommand``; dispatch
        calls it with the ``Interaction`` and one keyword argument per
        declared option present in the payload, so signature defaults
        apply to omitted options.
        """

        def decorator(fn: Callable[..., Awaitable[None]]) -> SlashCommand:
            command = slash_command(
                name=name,
                description=description,
                descriptions=descriptions,
                autocomplete=autocomplete,
                choices=choices,
                nsfw=nsfw,
            )(fn)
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

    def context_menu(
        self, *, name: str, kind: CommandType
    ) -> Callable[[Callable[..., Awaitable[None]]], SlashCommand]:
        """Register a user or message context menu command."""

        def decorator(fn: Callable[..., Awaitable[None]]) -> SlashCommand:
            command = context_menu_command(name=name, kind=kind)(fn)
            self.add_command(command)
            return command

        return decorator

    def autocomplete(
        self, command_name: str
    ) -> Callable[[Callable[..., Awaitable[Any]]], Callable[..., Awaitable[Any]]]:
        """Register an autocomplete handler for one command.

        The handler receives the interaction and returns choices, or
        answers directly with ``interaction.autocomplete``.
        """

        def decorator(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
            self._autocomplete_handlers[command_name] = fn
            return fn

        return decorator

    def prefix_command(
        self,
        *,
        name: str | None = None,
        aliases: tuple[str, ...] = (),
        description: str = "",
    ) -> Callable[[Callable[..., Awaitable[None]]], PrefixCommand]:
        """Register a prefix command; requires MESSAGE_CONTENT intent."""

        def decorator(fn: Callable[..., Awaitable[None]]) -> PrefixCommand:
            command = prefix_command(name=name, aliases=aliases, description=description)(fn)
            self._prefix_commands[command.name] = command
            for alias in aliases:
                self._prefix_commands[alias] = command
            return command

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
        url = str(gateway_info["url"])
        recommended = int(gateway_info.get("shards", 1))  # pyright: ignore[reportUnknownArgumentType]
        shard_count: int | Literal["recommended"] = self.shard_count
        count = recommended if shard_count == "recommended" else shard_count
        ids = self.shard_ids if self.shard_ids is not None else tuple(range(count))
        if count < 1 or not ids or any(shard_id < 0 or shard_id >= count for shard_id in ids):
            raise ValueError("invalid shard configuration")
        session_limit: Any = gateway_info.get("session_start_limit") or {}
        limiter = IdentifyLimiter(int(session_limit.get("max_concurrency", 1)))
        self._gateways = {}
        for shard_id in ids:
            gateway = GatewayClient(
                token=token,
                intents=self.intents,
                on_dispatch=self.handle_dispatch,
                shard=(shard_id, count) if count > 1 or self.shard_ids is not None else None,
                identify_gate=(lambda sid=shard_id: limiter.acquire(sid)) if len(ids) > 1 else None,
            )
            self._gateways[shard_id] = gateway
        self._gateway = next(iter(self._gateways.values()))
        await asyncio.gather(*(gateway.run(url) for gateway in self._gateways.values()))

    def run(self, token: str) -> None:
        """Blocking entry point, like ``discord.py``."""
        asyncio.run(self.start(token))

    async def close(self) -> None:
        for voice in list(self._voice_clients.values()):
            await voice.disconnect()
        for gateway in self._gateways.values():
            await gateway.aclose()
        if self._gateway is not None and not self._gateways:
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

    async def handle_http_interaction(
        self,
        body: bytes,
        *,
        public_key: str,
        signature: str | None,
        timestamp: str | None,
    ) -> HttpInteractionResult:
        """Handle one HTTP-delivered interaction request.

        ``body`` is the raw request body exactly as received;
        ``signature`` and ``timestamp`` are the
        ``X-Signature-Ed25519`` and ``X-Signature-Timestamp`` header
        values, verified against the application ``public_key``
        before anything is parsed or dispatched. The handler's
        initial response is returned as the result body for the
        caller to send as the HTTP response; no bot token or gateway
        connection is involved. Followups and original-response
        edits still go through REST and require ``rest``.
        """
        if not verify_interaction_signature(public_key, signature, timestamp, body):
            return HttpInteractionResult(status=401)
        try:
            data: Any = json.loads(body)
        except ValueError:
            return HttpInteractionResult(status=400)
        if not isinstance(data, dict):
            return HttpInteractionResult(status=400)
        captured: list[Json] = []
        await self._dispatch_interaction(cast("Json", data), response_sink=captured.append)
        return HttpInteractionResult(status=200, body=captured[0] if captured else None)

    async def _dispatch_interaction(
        self, data: Json, response_sink: Callable[[Json], None] | None = None
    ) -> None:
        """Route one INTERACTION_CREATE payload.

        Ping is answered with pong, as the protocol requires.
        Application commands invoke the registered callback;
        components and modal submits invoke their registered handler.
        An unknown command, component, modal, or autocomplete handler
        is reported to ``on_error`` and is not answered on the
        caller's behalf; ``on_interaction`` receives the typed
        ``Interaction`` first (the untouched payload is on
        ``interaction.raw``), so the caller can answer it explicitly.
        Responding inside ``on_interaction`` takes over the
        interaction and skips typed routing; observing without
        responding lets routing proceed. Handler errors route to
        ``on_error`` and never kill the gateway.
        """
        try:
            interaction = Interaction.from_json(data, rest=self.rest, response_sink=response_sink)
            if self.application_id is None:
                self.application_id = interaction.application_id
            try:
                await self._emit("interaction", interaction)
            except Exception as exc:
                await self._report_error("interaction", exc)
            if interaction.responded:
                return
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
                        await self._report_error(
                            "interaction",
                            CommandError(f"unknown component: {interaction.custom_id}"),
                        )
                    else:
                        await handler(interaction)
                case InteractionType.APPLICATION_COMMAND_AUTOCOMPLETE:
                    handler = self._autocomplete_handlers.get(interaction.command_name or "")
                    if handler is None:
                        await self._report_error(
                            "interaction",
                            CommandError(
                                f"unknown autocomplete handler: {interaction.command_name}"
                            ),
                        )
                    else:
                        result = await handler(interaction)
                        if result is not None and not interaction.responded:
                            await interaction.autocomplete(list(result))
                case InteractionType.MODAL_SUBMIT:
                    handler = self._lookup_handler(
                        self._modal_handlers, self._modal_prefixes, interaction.custom_id
                    )
                    if handler is None:
                        await self._report_error(
                            "interaction",
                            CommandError(f"unknown modal: {interaction.custom_id}"),
                        )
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
            raise CommandError(f"unknown command: {interaction.command_name}")
        kwargs: dict[str, Any] = dict(command.defaults)
        parameter_types = dict(command.parameter_types)
        for option in command.options:
            if option.name in interaction.options:
                value = interaction.options[option.name]
                hint = parameter_types.get(option.name)
                if isinstance(value, Snowflake) and hint in {User, Member, Channel, Role}:
                    resolved: dict[Snowflake, Any] = {
                        User: interaction.resolved_users,
                        Member: interaction.resolved_members,
                        Channel: interaction.resolved_channels,
                        Role: interaction.resolved_roles,
                    }[hint]
                    if value not in resolved:
                        raise CommandError(
                            f"resolved {hint.__name__} missing for option {option.name!r}"
                        )
                    value = resolved[value]
                kwargs[option.name] = value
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

    async def _handle_dispatch(self, event: str, data: Json) -> None:  # noqa: PLR0915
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
                await self._dispatch_prefix(message)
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
            case "VOICE_STATE_UPDATE":
                state = VoiceState.from_json(data)
                if state.guild_id is not None:
                    self._voice_states[(state.guild_id, state.user_id)] = state
                    self._resolve_voice_waiter(state.guild_id)
                await self._emit("voice_state_update", state)
            case "VOICE_SERVER_UPDATE":
                server = VoiceServer.from_json(data)
                if server.guild_id is not None:
                    self._voice_servers[server.guild_id] = server
                    self._resolve_voice_waiter(server.guild_id)
                await self._emit("voice_server_update", server)
            case _:
                payload = GatewayPayload(event=event, data=data)
                await self._emit(event.lower(), payload)
                await self._emit("raw_event", event, data)

    # -- prefix commands --------------------------------------------------------
    async def _dispatch_prefix(self, message: Message) -> None:
        if self.command_prefix is None or message.author.bot:
            return
        if self.user is not None and message.author.id == self.user.id:
            return
        prefix: str | None = None
        if callable(self.command_prefix):
            prefix = self.command_prefix(message)
        elif isinstance(self.command_prefix, str):
            prefix = (
                self.command_prefix if message.content.startswith(self.command_prefix) else None
            )
        else:
            prefix = next(
                (item for item in self.command_prefix if message.content.startswith(item)), None
            )
        if prefix is None:
            return
        if not prefix or not message.content.startswith(prefix):
            await self._emit(
                "command_error",
                message,
                CommandError("command_prefix callable must return a prefix of the message"),
            )
            return
        # Exact matching: nothing is stripped after the prefix. A
        # caller who wants "! ping" writes the space into the prefix.
        rest = message.content[len(prefix) :]
        if not rest or rest[0].isspace():
            return
        name, _, arguments = rest.partition(" ")
        command = self._prefix_commands.get(name)
        if command is None:
            await self._emit("command_error", message, CommandError(f"unknown command: {name}"))
            return
        try:
            await command.invoke(message, arguments)
        except Exception as exc:
            await self._emit("command_error", message, exc)

    # -- gateway sends ----------------------------------------------------------
    def gateway_for_guild(self, guild_id: Snowflake | None) -> GatewayClient:
        if not self._gateways:
            if self._gateway is None:
                raise RuntimeError("client is not connected")
            return self._gateway
        count = max(self._gateways) + 1
        shard_id = shard_for_guild(int(guild_id), count) if guild_id is not None else 0
        gateway = self._gateways.get(shard_id)
        if gateway is None:
            raise RuntimeError(f"shard {shard_id} is not running in this process")
        return gateway

    async def update_presence(
        self, *, status: str = "online", activities: Sequence[Json] = (), afk: bool = False
    ) -> None:
        for gateway in self._gateways.values() or [self.gateway_for_guild(None)]:
            await gateway.send(
                Opcode.PRESENCE_UPDATE,
                {"since": None, "activities": list(activities), "status": status, "afk": afk},
            )

    async def request_guild_members(
        self,
        guild_id: Snowflake,
        *,
        query: str = "",
        limit: int = 0,
        user_ids: Sequence[Snowflake] = (),
        presences: bool = False,
        nonce: str | None = None,
    ) -> None:
        data: Json = {
            "guild_id": str(guild_id),
            "query": query,
            "limit": limit,
            "presences": presences,
        }
        if user_ids:
            data["user_ids"] = [str(user_id) for user_id in user_ids]
        if nonce is not None:
            data["nonce"] = nonce
        await self.gateway_for_guild(guild_id).send(Opcode.REQUEST_GUILD_MEMBERS, data)

    async def request_soundboard_sounds(self, guild_ids: Sequence[Snowflake]) -> None:
        if not guild_ids:
            raise ValueError("guild_ids must not be empty")
        await self.gateway_for_guild(guild_ids[0]).send(
            Opcode.REQUEST_SOUNDBOARD_SOUNDS,
            {"guild_ids": [str(guild_id) for guild_id in guild_ids]},
        )

    async def request_channel_info(self, guild_id: Snowflake, fields: Sequence[str]) -> None:
        await self.gateway_for_guild(guild_id).send(
            Opcode.REQUEST_CHANNEL_INFO,
            {"guild_id": str(guild_id), "fields": list(fields)},
        )

    async def update_voice_state(
        self,
        guild_id: Snowflake,
        channel_id: Snowflake | None,
        *,
        self_mute: bool = False,
        self_deaf: bool = False,
    ) -> None:
        await self.gateway_for_guild(guild_id).send(
            Opcode.VOICE_STATE_UPDATE,
            {
                "guild_id": str(guild_id),
                "channel_id": str(channel_id) if channel_id is not None else None,
                "self_mute": self_mute,
                "self_deaf": self_deaf,
            },
        )

    # -- voice ------------------------------------------------------------------
    def _resolve_voice_waiter(self, guild_id: Snowflake) -> None:
        waiter = self._voice_waiters.get(guild_id)
        if waiter is None or waiter.done() or self.user is None:
            return
        state = self._voice_states.get((guild_id, self.user.id))
        server = self._voice_servers.get(guild_id)
        if state is not None and server is not None and server.endpoint:
            waiter.set_result((state, server))

    async def connect_voice(
        self,
        guild_id: Snowflake,
        channel_id: Snowflake,
        *,
        self_mute: bool = False,
        self_deaf: bool = False,
        timeout: float = 15.0,  # noqa: ASYNC109
    ) -> VoiceClient:
        """Join a voice channel and return the connected voice client."""
        if self.user is None:
            raise RuntimeError("client user is unknown; wait for READY")
        loop = asyncio.get_running_loop()
        waiter: asyncio.Future[tuple[VoiceState, VoiceServer]] = loop.create_future()
        self._voice_waiters[guild_id] = waiter
        try:
            await self.update_voice_state(
                guild_id, channel_id, self_mute=self_mute, self_deaf=self_deaf
            )
            state, server = await asyncio.wait_for(waiter, timeout=timeout)
        finally:
            self._voice_waiters.pop(guild_id, None)
        voice = VoiceClient(
            guild_id=guild_id,
            channel_id=channel_id,
            user_id=self.user.id,
            session_id=state.session_id,
            server=server,
        )
        await voice.connect()
        self._voice_clients[guild_id] = voice
        return voice

    async def disconnect_voice(self, guild_id: Snowflake) -> None:
        voice = self._voice_clients.pop(guild_id, None)
        if voice is not None:
            await voice.disconnect()
        await self.update_voice_state(guild_id, None)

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
