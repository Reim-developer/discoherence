# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Prefix commands declared from typed signatures.

The same contract as slash commands: the signature is the schema.
Arguments split with shell quoting. Only a parameter annotated
``Rest`` consumes the remainder, exactly as written after the one
delimiter following the preceding argument; a parameter merely
named ``rest`` is an ordinary ``str``. Mentions convert to
``Snowflake`` values only for a ``Snowflake`` parameter.
"""

from __future__ import annotations

import inspect
import re
import shlex
import types
import typing
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, get_args, get_origin

from discoherence.errors import DiscoherenceError
from discoherence.models import Message
from discoherence.snowflake import Snowflake


class CommandError(DiscoherenceError):
    """A prefix command could not be parsed or converted."""


@dataclass(frozen=True, slots=True)
class _Rest:
    pass


Rest = Annotated[str, _Rest()]

_MENTION = re.compile(r"^<[@#](?:!|&)?(\d+)>$")
_INTEGER = re.compile(r"^[+-]?\d+$")
_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


def _convert(value: str, hint: Any, name: str) -> Any:
    if get_origin(hint) is Annotated:
        hint = get_args(hint)[0]
    if get_origin(hint) is types.UnionType or get_origin(hint) is typing.Union:
        args = [arg for arg in get_args(hint) if arg is not types.NoneType]
        if len(args) == 1:
            hint = args[0]
    try:
        if hint is str:
            return value
        if hint is int:
            if not _INTEGER.match(value):
                raise CommandError(f"invalid value for {name}: {value!r}")
            return int(value)
        if hint is float:
            if not _NUMBER.match(value):
                raise CommandError(f"invalid value for {name}: {value!r}")
            return float(value)
        if hint is bool:
            if value == "true":
                return True
            if value == "false":
                return False
            raise CommandError(f"invalid value for {name}: {value!r}")
        if hint is Snowflake:
            match = _MENTION.match(value)
            return Snowflake.parse(match.group(1) if match else value)
    except (ValueError, TypeError) as exc:
        raise CommandError(f"invalid value for {name}: {value!r}") from exc
    raise CommandError(f"unsupported prefix parameter type {hint!r} for {name}")


def _token_spans(text: str) -> list[tuple[int, int]]:
    """Raw spans of shell-quoted tokens, in ``shlex.split`` order."""
    spans: list[tuple[int, int]] = []
    index = 0
    while index < len(text):
        while index < len(text) and text[index].isspace():
            index += 1
        if index >= len(text):
            break
        start = index
        quote: str | None = None
        while index < len(text):
            char = text[index]
            if quote is not None:
                if char == quote:
                    quote = None
                elif char == "\\" and quote == '"' and index + 1 < len(text):
                    index += 1
            elif char in {"'", '"'}:
                quote = char
            elif char == "\\" and index + 1 < len(text):
                index += 1
            elif char.isspace():
                break
            index += 1
        spans.append((start, index))
    return spans


def _remainder(argument_text: str, consumed: int) -> str:
    """Text after ``consumed`` arguments and one delimiter character.

    Nothing is stripped: extra leading, internal, and trailing
    spacing reaches the handler exactly as the user typed it.
    """
    if consumed == 0:
        return argument_text
    spans = _token_spans(argument_text)
    if consumed > len(spans):
        return ""
    end = spans[consumed - 1][1]
    if end < len(argument_text) and argument_text[end].isspace():
        end += 1
    return argument_text[end:]


@dataclass(frozen=True, slots=True)
class PrefixCommand:
    name: str
    callback: Callable[..., Awaitable[None]]
    aliases: tuple[str, ...] = ()
    description: str = ""

    async def invoke(self, message: Message, argument_text: str) -> None:
        hints = typing.get_type_hints(self.callback, include_extras=True)
        params = list(inspect.signature(self.callback).parameters.values())[1:]
        try:
            tokens = shlex.split(argument_text)
        except ValueError as exc:
            raise CommandError(f"could not parse arguments: {exc}") from exc
        kwargs: dict[str, Any] = {}
        index = 0
        for position, param in enumerate(params):
            hint = hints.get(param.name, str)
            is_rest = get_origin(hint) is Annotated and any(
                isinstance(arg, _Rest) for arg in get_args(hint)[1:]
            )
            if is_rest:
                if position != len(params) - 1:
                    raise CommandError("Rest parameter must be the last parameter")
                kwargs[param.name] = _remainder(argument_text, index)
                index = len(tokens)
                break
            if index >= len(tokens):
                if param.default is inspect.Parameter.empty:
                    raise CommandError(f"missing required argument: {param.name}")
                kwargs[param.name] = param.default
                continue
            kwargs[param.name] = _convert(tokens[index], hint, param.name)
            index += 1
        if index < len(tokens):
            raise CommandError(f"too many arguments for {self.name}")
        await self.callback(message, **kwargs)


def prefix_command(
    *, name: str | None = None, aliases: tuple[str, ...] = (), description: str = ""
) -> Callable[[Callable[..., Awaitable[None]]], PrefixCommand]:
    """Declare a prefix command from a typed coroutine function."""

    def decorator(fn: Callable[..., Awaitable[None]]) -> PrefixCommand:
        return PrefixCommand(
            name=name or fn.__name__, callback=fn, aliases=aliases, description=description
        )

    return decorator
