# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Prefix command example.

The bot needs the MESSAGE_CONTENT privileged intent enabled in the
Discord developer portal.

Run with DISCORD_TOKEN set:
    uv run python examples/prefix_bot.py
"""

import os

from discoherence import Client, Intents, Message, Rest

client = Client(
    intents=Intents.default() | Intents.MESSAGE_CONTENT,
    command_prefix="!",
)


@client.prefix_command(aliases=("e",), description="Echo text back")
async def echo(message: Message, text: Rest) -> None:
    await client.send_message(message.channel_id, text or "(nothing to echo)")


@client.prefix_command(description="Add two integers")
async def add(message: Message, left: int, right: int) -> None:
    await client.send_message(message.channel_id, str(left + right))


if __name__ == "__main__":
    client.run(os.environ["DISCORD_TOKEN"])
