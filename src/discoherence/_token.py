# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Bot token validation.

Callers pass the raw token exactly as issued. The library does not
strip whitespace or remove an ``Authorization`` header prefix on the
caller's behalf; each transport adds the form Discord requires.
"""

from __future__ import annotations


def validate_bot_token(token: str) -> str:
    """Return ``token`` unchanged, or reject a non-raw form."""
    if not token or token != token.strip() or token[:4].lower() == "bot ":
        raise ValueError(
            "bot token must be the raw bot token, without surrounding whitespace or a 'Bot ' prefix"
        )
    return token
