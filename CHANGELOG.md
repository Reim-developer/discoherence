# Changelog

## Unreleased

- Client: a malformed gateway payload routes to `on_error`
  under the lowercased event name instead of killing the
  gateway loop and forcing a reconnect replay.

- Gateway: fatal close codes raise `GatewayError` instead of
  reconnecting forever; invalid-sequence and session-timeout
  closes drop the session before reconnecting; `aclose`
  interrupts a live session and a pending reconnect sleep.

- Bot tokens are accepted with or without the "Bot " prefix at
  every entry point; REST sends the header form exactly once and
  gateway identify/resume send the raw token.

- REST: `list_current_user_guilds` with cursor pagination, shard,
  and approximate member and presence counts.
- REST: environment proxy settings are opt-in (`trust_env=False` by
  default, explicit `proxy` on `RESTClient` and `Client`), so client
  construction does not fail on proxy variables httpx cannot parse.

## 0.2.0

- Message components and modals: buttons, string selects, text
  inputs, and action rows, validated at construction.
- Interaction model with typed command options (including nested
  subcommands), component values, and modal fields; response,
  defer, update, modal, followup, and original-response edit with
  a local double-response guard.
- Client dispatch for commands, components, and modal submits by
  custom_id, exact match then longest prefix; ping answered with
  pong; unknown commands, components, and modals answered
  ephemerally.
- Command sync: application_id captured from READY,
  `sync_commands` bulk-overwrites global or guild commands.
- REST: `get_current_application`, bulk command overwrite routes,
  interaction followup and edit routes, components on
  `send_message`.

## 0.1.0

- Gateway v10 client with heartbeat zombie detection, resume, and
  bounded exponential reconnect.
- REST client with bucket rate limiting learned from response headers.
- Bounded entity caches with configurable capacities.
- Typed models, intents, permissions, and snowflakes.
- Slash commands declared from typed signatures.
- Channel obfuscation flag support.
