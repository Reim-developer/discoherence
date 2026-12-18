# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Bounded caches. Memory use is a configured limit, not a surprise."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

from discoherence.errors import CacheMiss
from discoherence.models import Channel, Guild, Message, User
from discoherence.snowflake import Snowflake


class BoundedCache[K, V]:
    """LRU cache with a hard capacity. ``capacity=0`` disables storage."""

    __slots__ = ("_capacity", "_data")

    def __init__(self, capacity: int) -> None:
        if capacity < 0:
            raise ValueError("capacity must be non-negative")
        self._capacity = capacity
        self._data: OrderedDict[K, V] = OrderedDict()

    @property
    def capacity(self) -> int:
        return self._capacity

    def __len__(self) -> int:
        return len(self._data)

    def __contains__(self, key: K) -> bool:
        return key in self._data

    def get(self, key: K) -> V:
        try:
            value = self._data[key]
        except KeyError:
            raise CacheMiss(str(key)) from None
        self._data.move_to_end(key)
        return value

    def get_or_none(self, key: K) -> V | None:
        if key not in self._data:
            return None
        return self.get(key)

    def put(self, key: K, value: V) -> None:
        if self._capacity == 0:
            return
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self._capacity:
            self._data.popitem(last=False)

    def discard(self, key: K) -> None:
        self._data.pop(key, None)

    def clear(self) -> None:
        self._data.clear()


@dataclass(frozen=True, slots=True)
class CachePolicy:
    """Capacities per entity kind. Defaults keep a small bot small."""

    guilds: int = 1_000
    channels: int = 10_000
    users: int = 10_000
    messages: int = 1_000

    @classmethod
    def none(cls) -> CachePolicy:
        return cls(guilds=0, channels=0, users=0, messages=0)


DEFAULT_CACHE_POLICY = CachePolicy()


class Cache:
    """Entity caches fed by gateway events."""

    __slots__ = ("channels", "guilds", "messages", "policy", "users")

    def __init__(self, policy: CachePolicy = DEFAULT_CACHE_POLICY) -> None:
        self.policy = policy
        self.guilds: BoundedCache[Snowflake, Guild] = BoundedCache(self.policy.guilds)
        self.channels: BoundedCache[Snowflake, Channel] = BoundedCache(self.policy.channels)
        self.users: BoundedCache[Snowflake, User] = BoundedCache(self.policy.users)
        self.messages: BoundedCache[Snowflake, Message] = BoundedCache(self.policy.messages)

    def clear(self) -> None:
        self.guilds.clear()
        self.channels.clear()
        self.users.clear()
        self.messages.clear()
