# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Core unit tests: snowflake, flags, cache, models, commands."""

from __future__ import annotations

import pytest

from discoherence import (
    BoundedCache,
    Channel,
    Embed,
    Intents,
    Permissions,
    Snowflake,
    slash_command,
)
from discoherence.errors import CacheMiss


def test_snowflake_round_trip_and_timestamp() -> None:
    sf = Snowflake.parse("175928847299117063")
    assert str(sf) == "175928847299117063"
    assert sf.created_at.year == 2016


def test_intents_default_excludes_privileged() -> None:
    default = Intents.default()
    assert not default & Intents.MESSAGE_CONTENT
    assert not default & Intents.GUILD_MEMBERS
    assert default & Intents.GUILD_MESSAGES


def test_permissions_administrator_implies_all() -> None:
    assert Permissions.ADMINISTRATOR.has(Permissions.BAN_MEMBERS)
    assert not Permissions.SEND_MESSAGES.has(Permissions.BAN_MEMBERS)


def test_bounded_cache_evicts_lru() -> None:
    cache: BoundedCache[int, str] = BoundedCache(2)
    cache.put(1, "a")
    cache.put(2, "b")
    assert cache.get(1) == "a"
    cache.put(3, "c")
    with pytest.raises(CacheMiss):
        cache.get(2)
    assert len(cache) == 2


def test_bounded_cache_zero_capacity_stores_nothing() -> None:
    cache: BoundedCache[int, str] = BoundedCache(0)
    cache.put(1, "a")
    assert len(cache) == 0
    assert cache.get_or_none(1) is None


def test_obfuscated_channel_detected_by_flag() -> None:
    channel = Channel.from_json(
        {
            "id": "123",
            "type": 0,
            "name": "___hidden___",
            "flags": 1 << 17,
            "future_field": {"anything": True},
        }
    )
    assert channel.obfuscated


def test_embed_validation() -> None:
    with pytest.raises(ValueError, match="256"):
        Embed(title="x" * 257)
    embed = Embed(title="t").add_field("a", "b", inline=True)
    assert embed.to_json()["fields"] == [{"name": "a", "value": "b", "inline": True}]


def test_slash_command_signature_is_schema() -> None:
    @slash_command(
        description="Roll dice",
        descriptions={"sides": "Number of sides", "label": "Result label"},
    )
    async def roll(interaction: object, sides: int, label: str | None = None) -> None:
        del interaction, sides, label

    payload = roll.to_json()
    assert payload["name"] == "roll"
    options = payload["options"]
    assert options[0]["name"] == "sides"
    assert options[0]["type"] == 4
    assert options[0]["required"] is True
    assert options[1]["required"] is False
