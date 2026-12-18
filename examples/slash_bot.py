# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Slash command, button, and modal example.

Run with DISCORD_TOKEN set:
    uv run python examples/slash_bot.py
"""

import os

from discoherence import (
    ActionRow,
    Button,
    ButtonStyle,
    Client,
    Intents,
    Interaction,
    Modal,
    TextInput,
    TextInputStyle,
)

client = Client(intents=Intents.default())


@client.event
async def on_ready() -> None:
    await client.sync_commands()
    print(f"Logged in as {client.user}; commands synced")


@client.command(description="Ping the bot")
async def ping(interaction: Interaction) -> None:
    await interaction.respond(
        "pong",
        components=[
            ActionRow(
                Button(style=ButtonStyle.SUCCESS, label="Again", custom_id="ping:again"),
                Button(label="Feedback", custom_id="ping:feedback"),
            )
        ],
    )


@client.component("ping:again")
async def on_again(interaction: Interaction) -> None:
    await interaction.update_message("pong, again")


@client.component("ping:feedback")
async def on_feedback_button(interaction: Interaction) -> None:
    await interaction.send_modal(
        Modal(
            custom_id="feedback",
            title="Feedback",
            components=[
                TextInput(custom_id="name", label="Name", max_length=50),
                TextInput(
                    custom_id="body",
                    label="Feedback",
                    style=TextInputStyle.PARAGRAPH,
                    required=False,
                ),
            ],
        )
    )


@client.modal("feedback")
async def on_feedback_submit(interaction: Interaction) -> None:
    await interaction.respond(f"Thanks, {interaction.fields['name']}.", ephemeral=True)


if __name__ == "__main__":
    client.run(os.environ["DISCORD_TOKEN"])
