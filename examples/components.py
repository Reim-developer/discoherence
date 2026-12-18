# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Build and validate a component payload without connecting.

This example runs offline; it prints the JSON that a message send or
interaction response would carry.

Run:
    uv run python examples/components.py
"""

import json

from discoherence import ActionRow, Button, ButtonStyle, Embed, SelectOption, StringSelect


def build_payload() -> dict[str, object]:
    embed = (
        Embed(title="Status", description="All systems nominal.", color=0x57F287)
        .add_field("Gateway", "connected", inline=True)
        .add_field("Cache", "bounded", inline=True)
    )
    rows = [
        ActionRow(
            Button(style=ButtonStyle.SUCCESS, label="Refresh", custom_id="status:refresh"),
        ),
        ActionRow(
            StringSelect(
                custom_id="status:range",
                placeholder="Range",
                options=(
                    SelectOption(label="Last hour", value="1h"),
                    SelectOption(label="Last day", value="1d"),
                ),
            ),
        ),
    ]
    return {"embeds": [embed.to_json()], "components": [row.to_json() for row in rows]}


if __name__ == "__main__":
    print(json.dumps(build_payload(), indent=2))
