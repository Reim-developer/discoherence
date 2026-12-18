# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Slash commands declared from typed signatures.

The signature is the schema: ``async def roll(interaction, sides: int)``
registers an integer option named ``sides``. No parallel decorator
arguments to drift out of sync with the function.
"""

from __future__ import annotations

import inspect
import types
import typing
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, get_args, get_origin

from discoherence.flags import ChannelType
from discoherence.models import Channel, Json, Member, Role, User
from discoherence.snowflake import Snowflake


class OptionType(IntEnum):
    SUB_COMMAND = 1
    SUB_COMMAND_GROUP = 2
    STRING = 3
    INTEGER = 4
    BOOLEAN = 5
    USER = 6
    CHANNEL = 7
    ROLE = 8
    MENTIONABLE = 9
    NUMBER = 10
    ATTACHMENT = 11


_TYPE_MAP: dict[type, OptionType] = {
    str: OptionType.STRING,
    int: OptionType.INTEGER,
    bool: OptionType.BOOLEAN,
    float: OptionType.NUMBER,
    User: OptionType.USER,
    Member: OptionType.USER,
    Channel: OptionType.CHANNEL,
    Role: OptionType.ROLE,
    Snowflake: OptionType.MENTIONABLE,
}


class CommandType(IntEnum):
    CHAT_INPUT = 1
    USER = 2
    MESSAGE = 3
    PRIMARY_ENTRY_POINT = 4


@dataclass(frozen=True, slots=True)
class Choice:
    """One fixed or autocomplete choice (at most 25 per option)."""

    name: str
    value: str | int | float

    def __post_init__(self) -> None:
        if not 1 <= len(self.name) <= 100:
            raise ValueError("choice name must be 1-100 characters")
        if isinstance(self.value, str) and len(self.value) > 100:
            raise ValueError("choice string value must be at most 100 characters")

    def to_json(self) -> Json:
        return {"name": self.name, "value": self.value}


@dataclass(frozen=True, slots=True)
class Option:
    name: str
    type: OptionType
    required: bool
    description: str
    choices: tuple[Choice, ...] = ()
    autocomplete: bool = False
    min_value: int | float | None = None
    max_value: int | float | None = None
    min_length: int | None = None
    max_length: int | None = None
    channel_types: tuple[ChannelType, ...] = ()

    def __post_init__(self) -> None:
        if not 1 <= len(self.name) <= 32:
            raise ValueError("option name must be 1-32 characters")
        if not 1 <= len(self.description) <= 100:
            raise ValueError("option description must be 1-100 characters")
        if len(self.choices) > 25:
            raise ValueError("option choices must be at most 25")
        if self.choices and self.autocomplete:
            raise ValueError("option cannot combine choices with autocomplete")
        if self.autocomplete and self.type not in {
            OptionType.STRING,
            OptionType.INTEGER,
            OptionType.NUMBER,
        }:
            raise ValueError("autocomplete requires a string, integer, or number option")
        if self.channel_types and self.type is not OptionType.CHANNEL:
            raise ValueError("channel_types require a channel option")
        if self.min_length is not None and not 0 <= self.min_length <= 6000:
            raise ValueError("option min_length must be 0-6000")
        if self.max_length is not None and not 1 <= self.max_length <= 6000:
            raise ValueError("option max_length must be 1-6000")

    def to_json(self) -> Json:
        out: Json = {
            "name": self.name,
            "description": self.description,
            "type": int(self.type),
            "required": self.required,
        }
        if self.choices:
            out["choices"] = [choice.to_json() for choice in self.choices]
        if self.autocomplete:
            out["autocomplete"] = True
        if self.min_value is not None:
            out["min_value"] = self.min_value
        if self.max_value is not None:
            out["max_value"] = self.max_value
        if self.min_length is not None:
            out["min_length"] = self.min_length
        if self.max_length is not None:
            out["max_length"] = self.max_length
        if self.channel_types:
            out["channel_types"] = [int(kind) for kind in self.channel_types]
        return out


@dataclass(frozen=True, slots=True)
class SlashCommand:
    name: str
    description: str
    callback: Callable[..., Awaitable[None]]
    options: tuple[Option, ...]
    defaults: tuple[tuple[str, Any], ...] = ()
    parameter_types: tuple[tuple[str, Any], ...] = ()
    type: CommandType = CommandType.CHAT_INPUT
    nsfw: bool = False

    def __post_init__(self) -> None:
        if not 1 <= len(self.name) <= 32:
            raise ValueError("command name must be 1-32 characters")
        if self.type is CommandType.CHAT_INPUT and not 1 <= len(self.description) <= 100:
            raise ValueError("chat command description must be 1-100 characters")
        if self.type is not CommandType.CHAT_INPUT and self.options:
            raise ValueError("context menu commands cannot carry options")
        if len(self.options) > 25:
            raise ValueError("command options must be at most 25")

    def to_json(self) -> Json:
        out: Json = {"name": self.name, "type": int(self.type)}
        if self.type is CommandType.CHAT_INPUT:
            out["description"] = self.description
            out["options"] = [o.to_json() for o in self.options]
        if self.nsfw:
            out["nsfw"] = True
        return out


# Context menu commands share registration and dispatch with slash
# commands; the alias keeps call sites readable.
type ApplicationCommand = SlashCommand


def _option_for(param: inspect.Parameter, hint: Any, description: str) -> Option:
    required = param.default is inspect.Parameter.empty
    resolved = hint
    if get_origin(hint) is types.UnionType or get_origin(hint) is typing.Union:
        args = [a for a in get_args(hint) if a is not types.NoneType]
        if len(args) == 1:
            resolved = args[0]
            required = False
    option_type = _TYPE_MAP.get(resolved)
    if option_type is None:
        raise TypeError(
            f"unsupported option type {hint!r} for parameter {param.name!r}; "
            "supported: str, int, bool, float and their Optional forms"
        )
    return Option(name=param.name, type=option_type, required=required, description=description)


def slash_command(
    *,
    name: str | None = None,
    description: str,
    descriptions: dict[str, str] | None = None,
    autocomplete: tuple[str, ...] = (),
    choices: dict[str, tuple[Choice, ...]] | None = None,
    nsfw: bool = False,
) -> Callable[[Callable[..., Awaitable[None]]], SlashCommand]:
    """Declare a slash command from a typed coroutine function.

    ``description`` and one ``descriptions`` entry per option are
    required: the library does not invent user-facing text.
    """

    def decorator(fn: Callable[..., Awaitable[None]]) -> SlashCommand:
        hints = typing.get_type_hints(fn)
        params = list(inspect.signature(fn).parameters.values())
        if not params:
            raise TypeError("slash command must take an interaction parameter")
        from dataclasses import replace

        option_descriptions = descriptions or {}
        for p in params[1:]:
            if p.name not in option_descriptions:
                raise ValueError(f"option description is required for {p.name!r}")
        unknown = set(option_descriptions) - {p.name for p in params[1:]}
        if unknown:
            raise ValueError(f"descriptions for unknown options: {sorted(unknown)!r}")
        options = tuple(
            replace(
                _option_for(p, hints.get(p.name, str), option_descriptions[p.name]),
                autocomplete=p.name in autocomplete,
                choices=(choices or {}).get(p.name, ()),
            )
            for p in params[1:]
        )
        defaults = tuple(
            (p.name, p.default) for p in params[1:] if p.default is not inspect.Parameter.empty
        )
        return SlashCommand(
            name=name or fn.__name__,
            description=description,
            callback=fn,
            options=options,
            defaults=defaults,
            parameter_types=tuple((p.name, hints.get(p.name, str)) for p in params[1:]),
            nsfw=nsfw,
        )

    return decorator


def context_menu_command(
    *, name: str, kind: CommandType
) -> Callable[[Callable[..., Awaitable[None]]], SlashCommand]:
    """Declare a user or message context menu command."""

    if kind not in {CommandType.USER, CommandType.MESSAGE}:
        raise ValueError("context menu type must be USER or MESSAGE")

    def decorator(fn: Callable[..., Awaitable[None]]) -> SlashCommand:
        return SlashCommand(
            name=name,
            description="",
            callback=fn,
            options=(),
            type=kind,
        )

    return decorator
