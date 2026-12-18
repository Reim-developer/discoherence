# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""HTTP interactions endpoint example, no gateway connection.

Discord delivers slash commands, components, and modal submits as
signed HTTPS POSTs to the Interactions Endpoint URL set on the
application. Point that URL at a public HTTPS address forwarding to
this server. The initial response needs no bot token; followups and
other REST calls still do.

Run with DISCORD_PUBLIC_KEY set to the application public key:
    uv run --extra http python examples/http_interactions.py
"""

import asyncio
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from discoherence import Client, Intents, Interaction

client = Client(intents=Intents.default())


@client.command(description="Ping the bot")
async def ping(interaction: Interaction) -> None:
    await interaction.respond("pong")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        result = asyncio.run(
            client.handle_http_interaction(
                body,
                public_key=os.environ["DISCORD_PUBLIC_KEY"],
                signature=self.headers.get("X-Signature-Ed25519"),
                timestamp=self.headers.get("X-Signature-Timestamp"),
            )
        )
        payload = json.dumps(result.body).encode() if result.body is not None else b""
        self.send_response(result.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
