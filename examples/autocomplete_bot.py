# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Autocomplete and context menu example.

Run with DISCORD_TOKEN set:
    uv run python examples/autocomplete_bot.py
"""

import os

from discoherence import Choice, Client, CommandType, Intents, Interaction

FRUITS = ("apple", "apricot", "banana", "blueberry", "cherry")

client = Client(intents=Intents.default())


@client.event
async def on_ready() -> None:
    await client.sync_commands()
    print(f"Logged in as {client.user}; commands synced")


@client.command(
    description="Pick a fruit",
    descriptions={"name": "Fruit name"},
    autocomplete=("name",),
)
async def fruit(interaction: Interaction, name: str) -> None:
    await interaction.respond(f"You picked {name}.")


@client.autocomplete("fruit")
async def fruit_complete(interaction: Interaction) -> list[Choice]:
    typed = str(interaction.options.get("name", "")).lower()
    return [Choice(name, name) for name in FRUITS if name.startswith(typed)][:25]


@client.context_menu(name="Inspect user", kind=CommandType.USER)
async def inspect(interaction: Interaction) -> None:
    target = interaction.target_user
    name = target.username if target is not None else "unknown"
    await interaction.respond(f"Inspecting {name}.", ephemeral=True)


if __name__ == "__main__":
    client.run(os.environ["DISCORD_TOKEN"])
