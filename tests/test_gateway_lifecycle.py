# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Gateway lifecycle regressions: fatal closes, close, token form."""

from __future__ import annotations

import httpx
import pytest

from discoherence import Intents, RESTClient
from discoherence.gateway import GatewayState, identify_payload, resume_payload


def test_bot_token_prefix_is_normalized_everywhere() -> None:
    identify = identify_payload("  Bot token  ", Intents.GUILDS)
    assert identify["d"]["token"] == "token"
    state = GatewayState(session_id="s1", sequence=1)
    assert resume_payload("Bot token", state)["d"]["token"] == "token"
    with pytest.raises(ValueError, match="token"):
        identify_payload("Bot ", Intents.GUILDS)


async def test_rest_bot_token_prefix_is_not_doubled() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"id": "1", "username": "bot", "discriminator": "0"})

    rest = RESTClient("Bot token", transport=httpx.MockTransport(handler))
    await rest.get_current_user()
    assert seen["auth"] == "Bot token"
    await rest.close()
