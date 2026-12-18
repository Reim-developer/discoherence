# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Bucket-aware rate limiting driven by Discord response headers.

Discord does not publish per-route limits; the only correct source is
the ``X-RateLimit-*`` headers on each response, keyed by bucket hash.
A global 429 pauses every route. This module implements exactly that,
with an injectable clock so behaviour is testable offline.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field

type Clock = Callable[[], float]
type Sleeper = Callable[[float], Awaitable[None]]


@dataclass(slots=True)
class _Bucket:
    remaining: int = 1
    reset_at: float = 0.0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class RateLimiter:
    """Per-bucket limiter plus a global pause."""

    def __init__(self, *, clock: Clock = time.monotonic, sleep: Sleeper = asyncio.sleep) -> None:
        self._clock = clock
        self._sleep = sleep
        self._buckets: dict[str, _Bucket] = {}
        self._route_bucket: dict[str, str] = {}
        self._global_until: float = 0.0

    def _bucket_for(self, route: str) -> _Bucket:
        key = self._route_bucket.get(route, route)
        return self._buckets.setdefault(key, _Bucket())

    async def acquire(self, route: str) -> None:
        """Wait until ``route`` may be called, then reserve one slot."""
        while True:
            now = self._clock()
            wait = self._global_until - now
            bucket = self._bucket_for(route)
            if bucket.remaining <= 0:
                wait = max(wait, bucket.reset_at - now)
            if wait <= 0:
                bucket.remaining -= 1
                return
            await self._sleep(wait)

    def update(self, route: str, headers: Mapping[str, str]) -> None:
        """Learn bucket state from response headers."""
        bucket_hash = headers.get("x-ratelimit-bucket")
        if bucket_hash:
            self._route_bucket[route] = bucket_hash
        bucket = self._bucket_for(route)
        remaining = headers.get("x-ratelimit-remaining")
        if remaining is not None:
            bucket.remaining = int(remaining)
        reset_after = headers.get("x-ratelimit-reset-after")
        if reset_after is not None:
            bucket.reset_at = self._clock() + float(reset_after)

    def pause_global(self, seconds: float) -> None:
        self._global_until = max(self._global_until, self._clock() + seconds)

    def pause_route(self, route: str, seconds: float) -> None:
        bucket = self._bucket_for(route)
        bucket.remaining = 0
        bucket.reset_at = max(bucket.reset_at, self._clock() + seconds)
