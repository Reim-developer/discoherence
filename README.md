# discoherence

[![CI](https://github.com/Reim-developer/discoherence/actions/workflows/ci.yml/badge.svg)](https://github.com/Reim-developer/discoherence/actions/workflows/ci.yml)
[![Docs](https://github.com/Reim-developer/discoherence/actions/workflows/docs.yml/badge.svg)](https://reim-developer.github.io/discoherence/)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab?logo=python&logoColor=white)](https://www.python.org/)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

<img src="https://raw.githubusercontent.com/Reim-developer/discoherence/master/docs/_static/logo.svg" alt="discoherence logo" width="72">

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
| 🛡️ Explicitness | Required intents and command/option descriptions; raw unpadded bot token; exact prefix matching with no stripping; unknown interactions are reported, not answered implicitly |
| 🔤 Typing | `pyright --strict` clean; snowflakes are a distinct type, not bare `int` |
| 🗄️ Cache | Bounded LRU per entity kind, configured by `CachePolicy`; memory is a limit, not a surprise |
| ⚡ Rate limits | Bucket state learned from `X-RateLimit-*` headers; global 429 pauses every route; bounded retries |
| 🔌 Gateway | Heartbeat with zombie detection, resume, exponential backoff with jitter, fatal close codes stop |
| 📦 Models | Immutable; unknown fields preserved in `raw`, never fatal on deploy day |
| ⌨️ Slash commands | The typed signature is the schema; no parallel decorator arguments; `sync_commands` bulk-overwrites global or guild commands |
| 🧩 Components and modals | Buttons, entity selects, Components V2 layout, and modern modal fields validated against Discord limits at construction, not by HTTP 400 |
| 🎙️ Voice | Gateway v8, UDP media, AEAD transport, and DAVE end-to-end encryption via `discoherence[voice]` |
| 🌿 Sharding | One shard by default; explicit count, ids, or opt-in `shard_count="recommended"`, max-concurrency identify buckets, guild routing |
| 💬 Commands | Slash, context menu, autocomplete, and prefix commands, all declared from typed signatures |
| 🌐 API coverage | All 250 official v10 operations in the route registry; all 82 gateway receive events |
| ↩️ Interactions | One initial response, enforced locally; followups and original-response edits through the interaction webhook; unknown handlers are reported to `on_error`, never answered implicitly; HTTP delivery with Ed25519 signature verification via `discoherence[http]`, no gateway or token needed to answer |
| 🐛 Errors | Typed (`HTTPError` with Discord code, `RateLimited`, `GatewayError`); handler errors route to `on_error` |
| 🧪 Testing | Transport and clock are injectable; the full test suite runs offline |
| 🕘 API currency | v10; channel obfuscation (`CHANNEL_OBFUSCATED`, 2026-11-16) detected by flag |

## Install

```sh
uv add discoherence
uv add "discoherence[http]"   # HTTP interactions endpoint
uv add "discoherence[voice]"  # voice and DAVE
```

Python 3.12 or newer.

## Documentation

The documentation site is at
<https://reim-developer.github.io/discoherence/>. Explanations are
Markdown with an icon per concept ([docs/design.md](docs/design.md));
runnable examples are in [examples/](examples/) and included verbatim
in [docs/examples.rst](docs/examples.rst). The API reference is in
[docs/api/index.rst](docs/api/index.rst), one reStructuredText file per
class, built with Sphinx.

## License

Apache-2.0. Recipients must credit discoherence via a link to its
repository in their NOTICE file, per section 4(d) of the license; see
[NOTICE](NOTICE).

Old gateway, new state -
every cache knows its bound,
nothing grows unseen.
