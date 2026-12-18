# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Snowflake identifiers as a distinct type, not a bare int."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Self

DISCORD_EPOCH_MS = 1420070400000


@dataclass(frozen=True, slots=True, order=True)
class Snowflake:
    """A Discord snowflake. Construct via ``Snowflake.parse`` from wire data."""

    value: int

    def __post_init__(self) -> None:
        if self.value < 0:
            raise ValueError("snowflake must be non-negative")

    @classmethod
    def parse(cls, raw: str | int) -> Self:
        return cls(int(raw))

    @property
    def created_at(self) -> datetime:
        ms = (self.value >> 22) + DISCORD_EPOCH_MS
        return datetime.fromtimestamp(ms / 1000, tz=UTC)

    @property
    def worker_id(self) -> int:
        return (self.value >> 17) & 0x1F

    @property
    def process_id(self) -> int:
        return (self.value >> 12) & 0x1F

    @property
    def increment(self) -> int:
        return self.value & 0xFFF

    def __str__(self) -> str:
        return str(self.value)

    def __int__(self) -> int:
        return self.value
