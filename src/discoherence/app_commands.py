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

from discoherence.models import Json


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
}


@dataclass(frozen=True, slots=True)
class Option:
    name: str
    type: OptionType
    required: bool
    description: str = "No description."

    def to_json(self) -> Json:
        return {
            "name": self.name,
            "description": self.description,
            "type": int(self.type),
            "required": self.required,
        }


@dataclass(frozen=True, slots=True)
class SlashCommand:
    name: str
    description: str
    callback: Callable[..., Awaitable[None]]
    options: tuple[Option, ...]
    defaults: tuple[tuple[str, Any], ...] = ()

    def to_json(self) -> Json:
        return {
            "name": self.name,
            "description": self.description,
            "type": 1,
            "options": [o.to_json() for o in self.options],
        }


def _option_for(param: inspect.Parameter, hint: Any) -> Option:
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
    return Option(name=param.name, type=option_type, required=required)


def slash_command(
    *, name: str | None = None, description: str = "No description."
) -> Callable[[Callable[..., Awaitable[None]]], SlashCommand]:
    """Declare a slash command from a typed coroutine function."""

    def decorator(fn: Callable[..., Awaitable[None]]) -> SlashCommand:
        hints = typing.get_type_hints(fn)
        params = list(inspect.signature(fn).parameters.values())
        if not params:
            raise TypeError("slash command must take an interaction parameter")
        options = tuple(_option_for(p, hints.get(p.name, str)) for p in params[1:])
        defaults = tuple(
            (p.name, p.default)
            for p in params[1:]
            if p.default is not inspect.Parameter.empty
        )
        return SlashCommand(
            name=name or fn.__name__,
            description=description,
            callback=fn,
            options=options,
            defaults=defaults,
        )

    return decorator
