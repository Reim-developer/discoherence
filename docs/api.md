# API reference

## Client

`Client(*, intents=None, cache_policy=None, rest=None, proxy=None,
trust_env=False, verify=True)`

- `event(fn)` registers an `on_<name>` coroutine. Events: `ready`,
  `message`, `message_edit`, `message_delete`, `channel_create`,
  `channel_update`, `channel_delete`, `guild_join`, `guild_update`,
  `guild_remove`, `guild_unavailable`, `interaction` (the raw
  INTERACTION_CREATE payload, emitted before typed dispatch),
  `raw_event` (unknown gateway events, delivered raw),
  `error(event, exc)`.
- `run(token)` blocks; `await start(token)` is the async form.
  The token may carry the `Bot ` prefix or not; both forms are
  accepted everywhere a token is taken.
- `application_id` is captured from the READY payload;
  `await fetch_application()` records it from REST instead.
- `get_channel(id)`, `get_guild(id)`, `get_user(id)` read the bounded
  cache and return `None` on a miss.
- `send_message(channel_id, content, *, embeds=None, components=None)`
  sends through REST.
- `await close()` stops the gateway session, including a pending
  reconnect, and closes REST. A fatal gateway close code
  (authentication, intents, sharding) raises `GatewayError` from
  `start` instead of reconnecting.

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
max_rate_limit_retries=3, proxy=None, trust_env=False, verify=True)`.
Environment proxy settings are ignored unless `trust_env` is set;
`proxy` sets an explicit proxy and `verify` sets TLS verification
(`True`, a CA bundle path, or an `ssl.SSLContext`). Methods:
`get_current_user`, `get_user`,
`list_current_user_guilds(before=None, after=None, limit=200,
shard=None, with_counts=False)`, `get_current_application`,
`get_gateway_bot`, `get_guild`,
`get_channel`, `list_guild_channels`, `send_message` (with
`embeds`, `components`, `reply_to`, `suppress_notifications`),
`edit_message`, `delete_message`, `get_message`, `add_reaction`,
`bulk_overwrite_global_commands(application_id, commands)`,
`bulk_overwrite_guild_commands(application_id, guild_id, commands)`,
`create_interaction_response`, `create_followup_message`,
`edit_original_interaction_response`, and the generic
`request(method, route, *, json=None, params=None)`.

`list_guild_channels` returns only channels visible to the bot; since
2026-11-16 Discord omits channels without `VIEW_CHANNEL`, and absence
does not mean deletion. Gateway channels in that state carry
`Channel.obfuscated is True`.

## Slash commands

```python
from discoherence import Client, Interaction

client = Client()


@client.command(description="Roll dice")
async def roll(interaction: Interaction, sides: int, label: str = "roll") -> None:
    await interaction.respond(f"{label}: {sides}")
```

Supported option types: `str`, `int`, `bool`, `float`, and their
`Optional` forms. `SlashCommand.to_json()` is the registration
payload; the standalone `slash_command` decorator builds one without
registering it, and `client.add_command(command)` registers it.

`await client.sync_commands()` bulk-overwrites the global commands;
`await client.sync_commands(guild_id)` overwrites one guild's
commands. Both require `application_id` and raise `RuntimeError`
while it is unknown.

Dispatch: an application-command interaction invokes the registered
callback with the `Interaction` and one keyword argument per declared
option present in the payload; signature defaults apply to omitted
options. A command registered as `"name subcommand"` matches that
subcommand of `name`. An unknown command receives an ephemeral
"Unknown command." response.

## Components and modals

`Button(style=ButtonStyle.PRIMARY, label=None, custom_id=None,
url=None, disabled=False, emoji=None, sku_id=None)`,
`StringSelect(custom_id, options, placeholder=None, min_values=1,
max_values=1, disabled=False)` with `SelectOption(label, value,
description=None, emoji=None, default=False)`,
`TextInput(custom_id, label, style=TextInputStyle.SHORT,
min_length=None, max_length=None, required=True, value=None,
placeholder=None)`, `ActionRow(*components)`, and
`Modal(custom_id, title, components)`. `emoji` is a unicode name or
a `PartialEmoji(name=None, id=None, animated=False)`.

Documented Discord limits are validated at construction: `custom_id`
at most 100 characters, button label at most 80, select options 1-25,
modal title and text input label at most 45. An action row holds at
most five buttons or a single select or text input; a message or
modal carries at most five rows. Link buttons require `url` and
forbid `custom_id`; premium buttons require `sku_id`; other buttons
require `custom_id` and forbid `url`. Bare `TextInput` items passed
to `Modal` are wrapped in their own row. Every builder serializes
with `to_json()`.

Handlers register by `custom_id`, exact match first, then the
longest registered prefix:

```python
@client.component("item:", prefix=True)
async def on_item(interaction: Interaction) -> None: ...


@client.modal("feedback")
async def on_feedback(interaction: Interaction) -> None: ...
```

An unknown component or modal receives an ephemeral response instead
of hanging.

## Interactions

`Interaction.from_json(raw, rest=None)` parses one payload: `id`,
`type` (`InteractionType`), `token`, `application_id`, `guild_id`,
`channel_id`, `user`, `member`, `data`, and `raw`. Command
interactions expose `command_name`, `subcommand_group`, `subcommand`,
and `options`, a dict of leaf option values with subcommand options
flattened in; user, channel, role, mentionable, and attachment
options are `Snowflake`, the rest keep their JSON types. Component
interactions expose `custom_id`, `component_type`, and `values`.
Modal submits expose `custom_id` and `fields`, a dict of text input
values by `custom_id`.

Ping interactions are answered with pong automatically. Autocomplete
interactions are delivered raw to `on_interaction` only.

One initial response per interaction, enforced locally:

- `await interaction.respond(content=None, *, embeds=None,
  components=None, ephemeral=False)` sends a channel message;
  `ephemeral=True` sets flag 64.
- `await interaction.defer(ephemeral=False, update=False)`
  acknowledges; `update=True` is the component form with no loading
  state.
- `await interaction.update_message(content=None, *, embeds=None,
  components=None)` replaces the component's message.
- `await interaction.send_modal(modal)` opens a modal.
- `await interaction.pong()` answers a ping.

A second initial response raises `AlreadyRespondedError`. After the
initial response, `await interaction.followup(...)` sends an
additional message and `await interaction.edit_original(...)` edits
the original response; both return the `Message` and raise
`AlreadyRespondedError` before the initial response.
`interaction.responded` reports the state.

`InteractionResponse` builds the same callback payloads without
sending: `pong()`, `channel_message(...)`, `deferred(ephemeral=...)`,
`deferred_update()`, `update_message(...)`, and `modal(modal)`.

Handler errors route to `on_error`, or to the `discoherence.client`
logger when no error handler is registered; they never kill the
gateway loop. A malformed gateway payload is reported the same
way, under the lowercased event name.

## Errors

`DiscoherenceError` is the base. `HTTPError(status, code, message)`,
`RateLimited(retry_after, global_)`, `GatewayError(message,
close_code=...)` with `fatal` for non-retryable close codes,
`AlreadyRespondedError`, and `CacheMiss`.
