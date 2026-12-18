# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Prefix commands declared from typed signatures.

The same contract as slash commands: the signature is the schema.
Arguments split with shell quoting, a trailing ``str`` parameter
named ``rest`` (or annotated ``Rest``) consumes the remainder, and
mentions convert to ``Snowflake`` values.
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
            return int(value)
        if hint is float:
            return float(value)
        if hint is bool:
            lowered = value.lower()
            if lowered in {"true", "yes", "on", "1"}:
                return True
            if lowered in {"false", "no", "off", "0"}:
                return False
            raise CommandError(f"invalid value for {name}: {value!r}")
        if hint is Snowflake:
            match = _MENTION.match(value)
            return Snowflake.parse(match.group(1) if match else value)
    except (ValueError, TypeError) as exc:
        raise CommandError(f"invalid value for {name}: {value!r}") from exc
    raise CommandError(f"unsupported prefix parameter type {hint!r} for {name}")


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
            is_rest = param.name == "rest" or (
                get_origin(hint) is Annotated
                and any(isinstance(arg, _Rest) for arg in get_args(hint)[1:])
            )
            if is_rest:
                # Re-split only up to this parameter so the remainder
                # keeps its original spacing and quoting.
                consumed = tokens[:index]
                remainder = argument_text
                for token in consumed:
                    found = remainder.find(token)
                    if found >= 0:
                        remainder = remainder[found + len(token) :]
                kwargs[param.name] = remainder.strip()
                index = len(tokens)
                break
            if index >= len(tokens):
                if param.default is inspect.Parameter.empty:
                    raise CommandError(f"missing required argument: {param.name}")
                kwargs[param.name] = param.default
                continue
            kwargs[param.name] = _convert(tokens[index], hint, param.name)
            index += 1
            _ = position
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
