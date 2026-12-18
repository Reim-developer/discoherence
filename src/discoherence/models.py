# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Immutable wire models. Unknown fields are preserved, never fatal.

Discord adds fields without notice; a model that crashes on an unknown
field breaks every bot on deploy day. Each model keeps the raw payload
in ``raw`` and exposes typed accessors for the documented fields.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Self

from discoherence.flags import ChannelFlags, ChannelType, MessageFlags, Permissions
from discoherence.snowflake import Snowflake

type Json = dict[str, Any]


def _sf(raw: Json, key: str) -> Snowflake:
    return Snowflake.parse(raw[key])  # type: ignore[arg-type]


def _opt_sf(raw: Json, key: str) -> Snowflake | None:
    value = raw.get(key)
    return Snowflake.parse(value) if value is not None else None  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class User:
    id: Snowflake
    username: str
    discriminator: str
    global_name: str | None
    avatar: str | None
    bot: bool
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def from_json(cls, raw: Json) -> Self:
        return cls(
            id=_sf(raw, "id"),
            username=str(raw["username"]),
            discriminator=str(raw.get("discriminator", "0")),
            global_name=raw.get("global_name"),
            avatar=raw.get("avatar"),
            bot=bool(raw.get("bot", False)),
            raw=raw,
        )

    @property
    def mention(self) -> str:
        return f"<@{self.id}>"

    @property
    def display_name(self) -> str:
        return self.global_name or self.username


@dataclass(frozen=True, slots=True)
class Role:
    id: Snowflake
    name: str
    color: int
    position: int
    permissions: Permissions
    managed: bool
    mentionable: bool
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def from_json(cls, raw: Json) -> Self:
        return cls(
            id=_sf(raw, "id"),
            name=str(raw["name"]),
            color=int(raw.get("color", 0)),
            position=int(raw.get("position", 0)),
            permissions=Permissions(int(raw.get("permissions", "0"))),
            managed=bool(raw.get("managed", False)),
            mentionable=bool(raw.get("mentionable", False)),
            raw=raw,
        )


@dataclass(frozen=True, slots=True)
class Channel:
    id: Snowflake
    type: ChannelType
    guild_id: Snowflake | None
    name: str | None
    topic: str | None
    position: int | None
    parent_id: Snowflake | None
    flags: ChannelFlags
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def from_json(cls, raw: Json) -> Self:
        return cls(
            id=_sf(raw, "id"),
            type=ChannelType(int(raw["type"])),
            guild_id=_opt_sf(raw, "guild_id"),
            name=raw.get("name"),
            topic=raw.get("topic"),
            position=raw.get("position"),
            parent_id=_opt_sf(raw, "parent_id"),
            flags=ChannelFlags(int(raw.get("flags", 0))),
            raw=raw,
        )

    @property
    def obfuscated(self) -> bool:
        """True when Discord hid this channel (no VIEW_CHANNEL, since 2026-11-16).

        Detect by flag, never by the ``___hidden___`` name.
        """
        return bool(self.flags & ChannelFlags.CHANNEL_OBFUSCATED)

    @property
    def mention(self) -> str:
        return f"<#{self.id}>"


@dataclass(frozen=True, slots=True)
class Guild:
    id: Snowflake
    name: str
    owner_id: Snowflake | None
    unavailable: bool
    member_count: int | None
    presence_count: int | None = None
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def from_json(cls, raw: Json) -> Self:
        return cls(
            id=_sf(raw, "id"),
            name=str(raw.get("name", "")),
            owner_id=_opt_sf(raw, "owner_id"),
            unavailable=bool(raw.get("unavailable", False)),
            member_count=raw.get("member_count", raw.get("approximate_member_count")),
            presence_count=raw.get("approximate_presence_count"),
            raw=raw,
        )


@dataclass(frozen=True, slots=True)
class Member:
    user: User | None
    nick: str | None
    role_ids: tuple[Snowflake, ...]
    joined_at: str | None
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def from_json(cls, raw: Json) -> Self:
        user_raw = raw.get("user")
        return cls(
            user=User.from_json(user_raw) if isinstance(user_raw, dict) else None,  # pyright: ignore[reportUnknownArgumentType]
            nick=raw.get("nick"),
            role_ids=tuple(Snowflake.parse(r) for r in raw.get("roles", [])),
            joined_at=raw.get("joined_at"),
            raw=raw,
        )


@dataclass(frozen=True, slots=True)
class Message:
    id: Snowflake
    channel_id: Snowflake
    guild_id: Snowflake | None
    author: User
    content: str
    timestamp: str
    edited_timestamp: str | None
    flags: MessageFlags
    pinned: bool
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def from_json(cls, raw: Json) -> Self:
        return cls(
            id=_sf(raw, "id"),
            channel_id=_sf(raw, "channel_id"),
            guild_id=_opt_sf(raw, "guild_id"),
            author=User.from_json(raw["author"]),
            content=str(raw.get("content", "")),
            timestamp=str(raw.get("timestamp", "")),
            edited_timestamp=raw.get("edited_timestamp"),
            flags=MessageFlags(int(raw.get("flags", 0))),
            pinned=bool(raw.get("pinned", False)),
            raw=raw,
        )


@dataclass(frozen=True, slots=True)
class Embed:
    """Builder for message embeds, validated at construction."""

    title: str | None = None
    description: str | None = None
    color: int | None = None
    url: str | None = None
    fields: tuple[tuple[str, str, bool], ...] = ()
    footer_text: str | None = None

    def __post_init__(self) -> None:
        if self.title is not None and len(self.title) > 256:
            raise ValueError("embed title exceeds 256 characters")
        if self.description is not None and len(self.description) > 4096:
            raise ValueError("embed description exceeds 4096 characters")
        if len(self.fields) > 25:
            raise ValueError("embed exceeds 25 fields")

    def add_field(self, name: str, value: str, *, inline: bool = False) -> Embed:
        from dataclasses import replace

        return replace(self, fields=(*self.fields, (name, value, inline)))

    def to_json(self) -> Json:
        out: Json = {}
        if self.title is not None:
            out["title"] = self.title
        if self.description is not None:
            out["description"] = self.description
        if self.color is not None:
            out["color"] = self.color
        if self.url is not None:
            out["url"] = self.url
        if self.fields:
            out["fields"] = [{"name": n, "value": v, "inline": i} for n, v, i in self.fields]
        if self.footer_text is not None:
            out["footer"] = {"text": self.footer_text}
        return out


@dataclass(frozen=True, slots=True)
class Application:
    """The bot application, as returned by GET /applications/@me."""

    id: Snowflake
    name: str
    description: str
    bot_public: bool
    bot_require_code_grant: bool
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def from_json(cls, raw: Json) -> Self:
        return cls(
            id=_sf(raw, "id"),
            name=str(raw.get("name", "")),
            description=str(raw.get("description", "")),
            bot_public=bool(raw.get("bot_public", False)),
            bot_require_code_grant=bool(raw.get("bot_require_code_grant", False)),
            raw=raw,
        )
