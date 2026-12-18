# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Bot token normalization.

Discord wants the raw token in gateway payloads and the
``Bot <token>`` form in the REST ``Authorization`` header. Callers
routinely paste the header form into both places, so every entry
point accepts either form and stores the raw token; each transport
adds exactly the form it needs.
"""

from __future__ import annotations


def normalize_bot_token(token: str) -> str:
    """Return the raw token, accepting an optional ``Bot `` prefix."""
    value = token.strip()
    if value.lower() == "bot":
        value = ""
    elif value[:4].lower() == "bot ":
        value = value[4:].strip()
    if not value:
        raise ValueError("bot token must not be empty")
    return value
