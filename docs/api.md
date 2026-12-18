# API reference

## Client

`Client(*, intents=None, cache_policy=None, rest=None)`

- `event(fn)` registers an `on_<name>` coroutine. Events: `ready`,
  `message`, `message_edit`, `message_delete`, `channel_create`,
  `channel_update`, `channel_delete`, `guild_join`, `guild_update`,
  `guild_remove`, `guild_unavailable`, `interaction`, `raw_event`
  (unknown gateway events, delivered raw), `error(event, exc)`.
- `run(token)` blocks; `await start(token)` is the async form.
- `get_channel(id)`, `get_guild(id)`, `get_user(id)` read the bounded
  cache and return `None` on a miss.
- `send_message(channel_id, content)` sends through REST.

## Intents and permissions

`Intents.default()` is every non-privileged intent.
`Intents.privileged()` is `GUILD_MEMBERS | GUILD_PRESENCES |
MESSAGE_CONTENT`. `Permissions.has(other)` accounts for
`ADMINISTRATOR`.

## Cache

`CachePolicy(guilds=1000, channels=10000, users=10000, messages=1000)`;
a capacity of `0` disables storage for that kind.
`CachePolicy.none()` disables all caching.

## REST

`RESTClient(token, *, transport=None, limiter=None,
max_rate_limit_retries=3)`. Methods: `get_current_user`, `get_user`,
`get_gateway_bot`, `get_guild`, `get_channel`, `list_guild_channels`,
`send_message`, `edit_message`, `delete_message`, `get_message`,
`add_reaction`, `create_interaction_response`, and the generic
`request(method, route, *, json=None, params=None)`.

`list_guild_channels` returns only channels visible to the bot; since
2026-11-16 Discord omits channels without `VIEW_CHANNEL`, and absence
does not mean deletion. Gateway channels in that state carry
`Channel.obfuscated is True`.

## Slash commands

```python
from discoherence import slash_command


@slash_command(description="Roll dice")
async def roll(interaction, sides: int, label: str | None = None) -> None:
    ...
```

Supported option types: `str`, `int`, `bool`, `float`, and their
`Optional` forms. `SlashCommand.to_json()` is the registration payload.

## Errors

`DiscoherenceError` is the base. `HTTPError(status, code, message)`,
`RateLimited(retry_after, global_)`, `GatewayError(message,
close_code=...)` with `fatal` for non-retryable close codes, and
`CacheMiss`.
