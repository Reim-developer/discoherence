# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Ping bot example.

Run with DISCORD_TOKEN set:
    uv run python examples/ping_bot.py
"""

import os

from discoherence import Client, Intents, Message

client = Client(intents=Intents.default() | Intents.MESSAGE_CONTENT)


@client.event
async def on_ready() -> None:
    print(f"Logged in as {client.user}")


@client.event
async def on_message(message: Message) -> None:
    if message.content == "!ping":
        await client.send_message(message.channel_id, "pong")


if __name__ == "__main__":
    client.run(os.environ["DISCORD_TOKEN"])
