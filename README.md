# discoherence

A typed-first Python library for the Discord API (v10).

```python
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


client.run(os.environ["DISCORD_TOKEN"])
```

## Design

| Concern | discoherence |
| --- | --- |
| Typing | `pyright --strict` clean; snowflakes are a distinct type, not bare `int` |
| Cache | Bounded LRU per entity kind, configured by `CachePolicy`; memory is a limit, not a surprise |
| Rate limits | Bucket state learned from `X-RateLimit-*` headers; global 429 pauses every route; bounded retries |
| Gateway | Heartbeat with zombie detection, resume, exponential backoff with jitter, fatal close codes stop |
| Models | Immutable; unknown fields preserved in `raw`, never fatal on deploy day |
| Slash commands | The typed signature is the schema; no parallel decorator arguments; `sync_commands` bulk-overwrites global or guild commands |
| Components and modals | Buttons, string selects, and text inputs validated against Discord limits at construction, not by HTTP 400 |
| Interactions | One initial response, enforced locally; followups and original-response edits through the interaction webhook; unknown commands answer ephemerally instead of hanging |
| Errors | Typed (`HTTPError` with Discord code, `RateLimited`, `GatewayError`); handler errors route to `on_error` |
| Testing | Transport and clock are injectable; the full test suite runs offline |
| API currency | v10; channel obfuscation (`CHANNEL_OBFUSCATED`, 2026-11-16) detected by flag |

## Install

```sh
uv add discoherence
```

Python 3.12 or newer.

## Documentation

The API reference is in [docs/api.md](docs/api.md).

## License

Apache-2.0. Recipients must credit discoherence via a link to its
repository in their NOTICE file, per section 4(d) of the license; see
[NOTICE](NOTICE).

Old gateway, new state -
every cache knows its bound,
nothing grows unseen.
