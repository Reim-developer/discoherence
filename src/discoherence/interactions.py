# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Interactions: typed payloads and exactly-one initial response.

An interaction token accepts one initial callback; a second one is a
programming error, so it raises ``AlreadyRespondedError`` locally
instead of surfacing as an opaque Discord 400. Followups and edits of
the original response remain available after the initial response.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING, Any, Self

from discoherence.app_commands import Choice, CommandType, OptionType
from discoherence.components import ActionRow, Modal, validate_rows
from discoherence.errors import AlreadyRespondedError
from discoherence.flags import MessageFlags
from discoherence.models import Channel, Embed, Json, Member, Message, Role, User
from discoherence.snowflake import Snowflake

if TYPE_CHECKING:
    from discoherence.rest import RESTClient


class InteractionType(IntEnum):
    PING = 1
    APPLICATION_COMMAND = 2
    MESSAGE_COMPONENT = 3
    APPLICATION_COMMAND_AUTOCOMPLETE = 4
    MODAL_SUBMIT = 5


class InteractionResponseType(IntEnum):
    PONG = 1
    CHANNEL_MESSAGE = 4
    DEFERRED_CHANNEL_MESSAGE = 5
    DEFERRED_UPDATE_MESSAGE = 6
    UPDATE_MESSAGE = 7
    APPLICATION_COMMAND_AUTOCOMPLETE_RESULT = 8
    MODAL = 9
    PREMIUM_REQUIRED = 10


def _message_data(
    content: str | None,
    embeds: Sequence[Embed] | None,
    components: Sequence[ActionRow] | None,
    ephemeral: bool,
) -> Json:
    data: Json = {}
    if content is not None:
        if len(content) > 2000:
            raise ValueError("message content exceeds 2000 characters")
        data["content"] = content
    if embeds:
        if len(embeds) > 10:
            raise ValueError("at most 10 embeds per message")
        data["embeds"] = [embed.to_json() for embed in embeds]
    if components:
        validate_rows(components)
        data["components"] = [row.to_json() for row in components]
    if ephemeral:
        data["flags"] = int(MessageFlags.EPHEMERAL)
    return data


class InteractionResponse:
    """Builders for interaction callback payloads."""

    @staticmethod
    def pong() -> Json:
        return {"type": int(InteractionResponseType.PONG)}

    @staticmethod
    def channel_message(
        content: str | None = None,
        *,
        embeds: Sequence[Embed] | None = None,
        components: Sequence[ActionRow] | None = None,
        ephemeral: bool = False,
    ) -> Json:
        return {
            "type": int(InteractionResponseType.CHANNEL_MESSAGE),
            "data": _message_data(content, embeds, components, ephemeral),
        }

    @staticmethod
    def deferred(*, ephemeral: bool = False) -> Json:
        data: Json = {}
        if ephemeral:
            data["flags"] = int(MessageFlags.EPHEMERAL)
        return {"type": int(InteractionResponseType.DEFERRED_CHANNEL_MESSAGE), "data": data}

    @staticmethod
    def deferred_update() -> Json:
        return {"type": int(InteractionResponseType.DEFERRED_UPDATE_MESSAGE)}

    @staticmethod
    def update_message(
        content: str | None = None,
        *,
        embeds: Sequence[Embed] | None = None,
        components: Sequence[ActionRow] | None = None,
    ) -> Json:
        return {
            "type": int(InteractionResponseType.UPDATE_MESSAGE),
            "data": _message_data(content, embeds, components, ephemeral=False),
        }

    @staticmethod
    def autocomplete(choices: Sequence[Choice]) -> Json:
        if len(choices) > 25:
            raise ValueError("autocomplete returns at most 25 choices")
        return {
            "type": int(InteractionResponseType.APPLICATION_COMMAND_AUTOCOMPLETE_RESULT),
            "data": {"choices": [choice.to_json() for choice in choices]},
        }

    @staticmethod
    def modal(modal: Modal) -> Json:
        return {"type": int(InteractionResponseType.MODAL), "data": modal.to_json()}


_SNOWFLAKE_OPTION_TYPES = {
    OptionType.USER,
    OptionType.CHANNEL,
    OptionType.ROLE,
    OptionType.MENTIONABLE,
    OptionType.ATTACHMENT,
}


def _parse_options(
    raw_options: list[Json],
) -> tuple[dict[str, Any], str | None, str | None]:
    """Flatten command options, descending into subcommands.

    Returns the leaf option values by name plus the subcommand group
    and subcommand names, when present. Snowflake-valued option types
    (user, channel, role, mentionable, attachment) become
    ``Snowflake``; string, integer, boolean, and number values keep
    their JSON types.
    """
    values: dict[str, Any] = {}
    group: str | None = None
    subcommand: str | None = None
    for option in raw_options:
        option_type = OptionType(int(option["type"]))
        name = str(option["name"])
        if option_type is OptionType.SUB_COMMAND_GROUP:
            group = name
            nested, _, subcommand = _parse_options(list(option.get("options", [])))
            values.update(nested)
        elif option_type is OptionType.SUB_COMMAND:
            subcommand = name
            nested, _, _ = _parse_options(list(option.get("options", [])))
            values.update(nested)
        else:
            value: Any = option.get("value")
            if option_type in _SNOWFLAKE_OPTION_TYPES and value is not None:
                value = Snowflake.parse(value)
            values[name] = value
    return values, group, subcommand


def _parse_modal_fields(raw_components: list[Json]) -> dict[str, Any]:
    fields: dict[str, Any] = {}

    def walk(node: Json) -> None:
        if "custom_id" in node and ("value" in node or "values" in node):
            fields[str(node["custom_id"])] = node.get("values", node.get("value"))
        component = node.get("component")
        if isinstance(component, dict):
            walk(component)  # pyright: ignore[reportUnknownArgumentType]
        for child in node.get("components", []):
            if isinstance(child, dict):
                walk(child)  # pyright: ignore[reportUnknownArgumentType]

    for row in raw_components:
        walk(row)
    return fields


@dataclass(slots=True)
class Interaction:
    """One INTERACTION_CREATE payload with its response state."""

    id: Snowflake
    type: InteractionType
    token: str
    application_id: Snowflake
    guild_id: Snowflake | None
    channel_id: Snowflake | None
    user: User | None
    member: Member | None
    data: Json
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)
    command_name: str | None = None
    subcommand_group: str | None = None
    subcommand: str | None = None
    options: dict[str, Any] = field(default_factory=dict[str, Any])
    custom_id: str | None = None
    component_type: int | None = None
    values: tuple[str, ...] = ()
    fields: dict[str, Any] = field(default_factory=dict[str, Any])
    command_type: CommandType = CommandType.CHAT_INPUT
    target_id: Snowflake | None = None
    focused_option: str | None = None
    focused_value: Any = None
    resolved_users: dict[Snowflake, User] = field(default_factory=dict[Snowflake, User])
    resolved_members: dict[Snowflake, Member] = field(default_factory=dict[Snowflake, Member])
    resolved_channels: dict[Snowflake, Channel] = field(default_factory=dict[Snowflake, Channel])
    resolved_roles: dict[Snowflake, Role] = field(default_factory=dict[Snowflake, Role])
    resolved_messages: dict[Snowflake, Message] = field(default_factory=dict[Snowflake, Message])
    _rest: RESTClient | None = field(default=None, repr=False, compare=False)
    _responded: bool = field(default=False, repr=False, compare=False)
    _response_sink: Callable[[Json], None] | None = field(default=None, repr=False, compare=False)

    @classmethod
    def from_json(
        cls,
        raw: Json,
        rest: RESTClient | None = None,
        response_sink: Callable[[Json], None] | None = None,
    ) -> Self:
        data: Json = raw.get("data") or {}
        member_raw = raw.get("member")
        member = Member.from_json(member_raw) if isinstance(member_raw, dict) else None  # pyright: ignore[reportUnknownArgumentType]
        user_raw = raw.get("user")
        user = User.from_json(user_raw) if isinstance(user_raw, dict) else None  # pyright: ignore[reportUnknownArgumentType]
        if user is None and member is not None:
            user = member.user
        interaction_type = InteractionType(int(raw["type"]))
        command_name: str | None = None
        group: str | None = None
        subcommand: str | None = None
        options: dict[str, Any] = {}
        custom_id: str | None = None
        component_type: int | None = None
        values: tuple[str, ...] = ()
        fields: dict[str, Any] = {}
        command_type = CommandType.CHAT_INPUT
        target_id: Snowflake | None = None
        focused: tuple[str, Any] | None = None
        resolved: Json = data.get("resolved") or {}
        if interaction_type in (
            InteractionType.APPLICATION_COMMAND,
            InteractionType.APPLICATION_COMMAND_AUTOCOMPLETE,
        ):
            command_name = str(data["name"]) if "name" in data else None
            command_type = CommandType(int(data.get("type", 1)))
            target_id = Snowflake.parse(data["target_id"]) if data.get("target_id") else None
            options, group, subcommand = _parse_options(list(data.get("options", [])))
            focused = _parse_focused(list(data.get("options", [])))
        elif interaction_type is InteractionType.MESSAGE_COMPONENT:
            custom_id = str(data["custom_id"]) if "custom_id" in data else None
            component_type = int(data["component_type"]) if "component_type" in data else None
            values = tuple(str(value) for value in data.get("values", []))
        elif interaction_type is InteractionType.MODAL_SUBMIT:
            custom_id = str(data["custom_id"]) if "custom_id" in data else None
            fields = _parse_modal_fields(list(data.get("components", [])))
        return cls(
            id=Snowflake.parse(raw["id"]),
            type=interaction_type,
            token=str(raw["token"]),
            application_id=Snowflake.parse(raw["application_id"]),
            guild_id=Snowflake.parse(raw["guild_id"]) if raw.get("guild_id") else None,
            channel_id=Snowflake.parse(raw["channel_id"]) if raw.get("channel_id") else None,
            user=user,
            member=member,
            data=data,
            raw=raw,
            command_name=command_name,
            subcommand_group=group,
            subcommand=subcommand,
            options=options,
            custom_id=custom_id,
            component_type=component_type,
            values=values,
            fields=fields,
            command_type=command_type,
            target_id=target_id,
            focused_option=focused[0] if focused else None,
            focused_value=focused[1] if focused else None,
            resolved_users={
                Snowflake.parse(key): User.from_json(value)
                for key, value in dict(resolved.get("users") or {}).items()
            },
            resolved_members={
                Snowflake.parse(key): Member.from_json(value)
                for key, value in dict(resolved.get("members") or {}).items()
            },
            resolved_channels={
                Snowflake.parse(key): Channel.from_json(value)
                for key, value in dict(resolved.get("channels") or {}).items()
            },
            resolved_roles={
                Snowflake.parse(key): Role.from_json(value)
                for key, value in dict(resolved.get("roles") or {}).items()
            },
            resolved_messages={
                Snowflake.parse(key): Message.from_json(value)
                for key, value in dict(resolved.get("messages") or {}).items()
            },
            _rest=rest,
            _response_sink=response_sink,
        )

    @property
    def target_user(self) -> User | None:
        return self.resolved_users.get(self.target_id) if self.target_id else None

    @property
    def target_member(self) -> Member | None:
        return self.resolved_members.get(self.target_id) if self.target_id else None

    @property
    def target_message(self) -> Message | None:
        return self.resolved_messages.get(self.target_id) if self.target_id else None

    @property
    def responded(self) -> bool:
        return self._responded

    def _require_rest(self) -> RESTClient:
        if self._rest is None:
            raise RuntimeError("interaction has no REST client; cannot respond")
        return self._rest

    async def _callback(self, body: Json) -> None:
        if self._responded:
            raise AlreadyRespondedError(
                f"interaction {self.id} already received its initial response; "
                "use followup() or edit_original() instead"
            )
        if self._response_sink is not None:
            # HTTP delivery: the initial response is the HTTP response
            # body, captured by the endpoint instead of a REST callback.
            self._responded = True
            self._response_sink(body)
            return
        rest = self._require_rest()
        self._responded = True
        try:
            await rest.create_interaction_response(self.id, self.token, body)
        except Exception:
            self._responded = False
            raise

    async def pong(self) -> None:
        await self._callback(InteractionResponse.pong())

    async def respond(
        self,
        content: str | None = None,
        *,
        embeds: Sequence[Embed] | None = None,
        components: Sequence[ActionRow] | None = None,
        ephemeral: bool = False,
    ) -> None:
        """Send the initial channel message response."""
        await self._callback(
            InteractionResponse.channel_message(
                content, embeds=embeds, components=components, ephemeral=ephemeral
            )
        )

    async def defer(self, *, ephemeral: bool = False, update: bool = False) -> None:
        """Acknowledge now, answer later via ``edit_original``.

        With ``update=True`` (component interactions) the original
        message shows no loading state and is edited in place.
        """
        body = (
            InteractionResponse.deferred_update()
            if update
            else InteractionResponse.deferred(ephemeral=ephemeral)
        )
        await self._callback(body)

    async def update_message(
        self,
        content: str | None = None,
        *,
        embeds: Sequence[Embed] | None = None,
        components: Sequence[ActionRow] | None = None,
    ) -> None:
        """Replace the message the component belongs to."""
        await self._callback(
            InteractionResponse.update_message(content, embeds=embeds, components=components)
        )

    async def autocomplete(self, choices: Sequence[Choice]) -> None:
        await self._callback(InteractionResponse.autocomplete(choices))

    async def send_modal(self, modal: Modal) -> None:
        await self._callback(InteractionResponse.modal(modal))

    def _require_responded(self, action: str) -> None:
        if not self._responded:
            raise AlreadyRespondedError(
                f"cannot {action} before the initial response to interaction {self.id}"
            )

    async def followup(
        self,
        content: str | None = None,
        *,
        embeds: Sequence[Embed] | None = None,
        components: Sequence[ActionRow] | None = None,
        ephemeral: bool = False,
    ) -> Message:
        """Send an additional message through the interaction webhook."""
        self._require_responded("send a followup")
        rest = self._require_rest()
        body = _message_data(content, embeds, components, ephemeral)
        return await rest.create_followup_message(self.application_id, self.token, body)

    async def edit_original(
        self,
        content: str | None = None,
        *,
        embeds: Sequence[Embed] | None = None,
        components: Sequence[ActionRow] | None = None,
    ) -> Message:
        """Edit the original response message."""
        self._require_responded("edit the original response")
        rest = self._require_rest()
        body = _message_data(content, embeds, components, ephemeral=False)
        return await rest.edit_original_interaction_response(self.application_id, self.token, body)


def _parse_focused(raw_options: list[Json]) -> tuple[str, Any] | None:
    for option in raw_options:
        if option.get("focused"):
            return str(option["name"]), option.get("value")
        nested = _parse_focused(list(option.get("options", [])))
        if nested is not None:
            return nested
    return None
