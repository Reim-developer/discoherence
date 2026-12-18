# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Error types. Every failure is explicit; nothing is swallowed."""

from __future__ import annotations


class DiscoherenceError(Exception):
    """Base class for all discoherence errors."""


class HTTPError(DiscoherenceError):
    """A non-success HTTP response from Discord."""

    def __init__(self, status: int, code: int | None, message: str) -> None:
        super().__init__(f"HTTP {status} (code {code}): {message}")
        self.status = status
        self.code = code
        self.message = message


class RateLimited(HTTPError):
    """HTTP 429 after exhausting the configured retries."""

    def __init__(self, retry_after: float, *, global_: bool, message: str = "rate limited") -> None:
        super().__init__(429, None, message)
        self.retry_after = retry_after
        self.global_ = global_


class GatewayError(DiscoherenceError):
    """Gateway protocol failure."""

    def __init__(self, message: str, *, close_code: int | None = None) -> None:
        super().__init__(message)
        self.close_code = close_code

    @property
    def fatal(self) -> bool:
        """Close codes that must not be retried (auth, intents, sharding)."""
        return self.close_code in {4004, 4010, 4011, 4012, 4013, 4014}


class AlreadyRespondedError(DiscoherenceError):
    """An interaction received, or has not yet received, its one response.

    Raised locally for a second initial response, and for a followup
    or original-response edit attempted before the initial response.
    """


class CacheMiss(DiscoherenceError):
    """A cache lookup found nothing. Raised instead of returning a stale guess."""
