# Changelog

## Unreleased

- `on_interaction` receives the typed `Interaction` (untouched
  payload on `interaction.raw`) instead of the raw payload dict, so
  an unknown command, component, modal, or autocomplete handler can
  be answered explicitly there, over the gateway and over HTTP
  alike. Responding inside `on_interaction` takes over the
  interaction and skips typed routing; observing without responding
  lets routing proceed.

- HTTP interactions: `Client.handle_http_interaction` verifies the
  Ed25519 signature against the application public key and
  dispatches to the same slash, component, modal, and autocomplete
  handlers as the gateway, returning the initial response in the
  HTTP response body. No gateway connection or bot token is needed
  to answer. `verify_interaction_signature` is exported for custom
  adapters; PyNaCl ships in the new `http` extra. A runnable
  endpoint example is in `examples/http_interactions.py`.

- Documentation: prose pages may be Markdown (MyST) beside the
  reStructuredText API reference, with Octicons marking each
  explanation; the design explanation is a Markdown page
  (`docs/design.md`), the landing cards carry icons, and the
  README gains CI, docs, Python, and license badges plus an icon
  per design concern.

- Documentation: annotated signatures are shown and
  syntax-highlighted in place instead of being moved into a
  parameter list with invented-looking defaults; the site gains a
  branded Furo theme, grouped API navigation, source links, copy
  buttons, and a landing page with install tabs and design cards.

- Explicit API contract: `Client` requires `intents`; slash
  commands require a command description and one description per
  option; bot tokens must be raw and unpadded (no implicit
  stripping or "Bot " prefix removal); prefix matching is exact
  with no stripping after the prefix, and only a `Rest`-annotated
  parameter consumes the remainder, preserving its spacing;
  prefix `bool` accepts only `true`/`false`; file-upload types
  must already be lowercase; one shard runs unless a count, ids,
  or `shard_count="recommended"` is given explicitly; unknown
  commands, components, modals, and autocomplete handlers are
  reported to `on_error` instead of being answered implicitly;
  a `Snowflake` option stays a `Snowflake` instead of being
  replaced by a resolved entity.

## 0.3.0

- Full Discord API v10 route registry: all 250 official operations
  callable through `RESTClient.call` with path-parameter, query, and
  body validation, multipart file uploads, and audit-log reasons.
- Gateway event registry for all 82 documented receive events;
  unmodeled dispatches arrive as `GatewayPayload` on their exact
  handler name and on `on_raw_event`.
- Voice: gateway v8, UDP IP discovery, RTP with AEAD transport
  encryption, speaking state, Opus frame playback, and DAVE
  end-to-end encryption through the optional `davey` dependency
  (`discoherence[voice]`).
- Sharding: recommended or explicit shard count and ids,
  max-concurrency identify buckets, guild-to-shard routing.
- Prefix commands from typed signatures with aliases, quoted
  arguments, mention conversion, and a rest argument.
- Autocomplete handlers, fixed choices, option constraints, entity
  option types, and user/message context menu commands with resolved
  targets.
- Entity select menus with default values; Components V2 layout
  (section, text display, thumbnail, media gallery, file, separator,
  container, collapsible, overflow menu); modern modal components
  (label, file upload, radio group, checkbox group, checkbox, color
  picker); polls.
- Gateway send operations: presence, guild member request,
  soundboard sound request, channel info request, voice state.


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
