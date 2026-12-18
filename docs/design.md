<!-- Copyright 2026 Scheherazade -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Design

This page is Markdown. Prose pages in this documentation may be
written in Markdown (MyST) or reStructuredText; the API reference
stays one reStructuredText file per class, because `autoclass`
directives are its native form. Both formats share the same
directives, cards, and Octicons, so an explanation looks the same
whichever format its author chose.

:::{admonition} The one rule
:class: tip

Explicit over implicit. What the developer must do is stated in
the signature or the constructor; the library does not strip,
guess, answer, or invent defaults on the caller's behalf.
:::

## The contract, explained

::::{grid} 1 2 2 3
:gutter: 3

:::{grid-item-card} {octicon}`shield-check;1.1em;sd-text-primary` Explicit contract
:link: api/Client
:link-type: doc

Required `intents`, a description for every command and option, a
raw unpadded bot token, and exact prefix matching with no
stripping. Unknown interactions are reported to `on_error`, never
answered implicitly.
:::

:::{grid-item-card} {octicon}`database;1.1em;sd-text-primary` Bounded cache
:link: api/CachePolicy
:link-type: doc

An LRU bound per entity kind, configured by `CachePolicy`. Memory
is a limit the developer sets, not a surprise the library springs.
:::

:::{grid-item-card} {octicon}`globe;1.1em;sd-text-primary` Full API coverage
:link: api/RESTClient
:link-type: doc

All 250 official Discord API v10 operations in the route registry
and all 82 gateway receive events. A typed convenience method is
added where it earns its place; the registry is the full surface.
:::

:::{grid-item-card} {octicon}`terminal;1.1em;sd-text-primary` Typed commands
:link: api/SlashCommand
:link-type: doc

Slash, context-menu, autocomplete, and prefix commands are
declared from their typed signatures. The signature is the schema,
so the two cannot drift apart.
:::

:::{grid-item-card} {octicon}`apps;1.1em;sd-text-primary` Components and modals
:link: api/Button
:link-type: doc

Buttons, entity selects, Components V2 layout, and modern modal
fields, validated against Discord limits at construction instead
of by an HTTP 400 at send time.
:::

:::{grid-item-card} {octicon}`broadcast;1.1em;sd-text-primary` Voice and DAVE
:link: api/VoiceClient
:link-type: doc

Voice gateway v8, UDP media, AEAD transport encryption, and DAVE
end-to-end encryption through the optional `discoherence[voice]`
extra.
:::

::::

## Why each choice

{octicon}`checklist;1em;sd-text-primary` **Typing.**
`pyright --strict` is clean and snowflakes are a distinct
`Snowflake` type, not a bare `int` that accepts any number.

{octicon}`zap;1em;sd-text-primary` **Rate limits.**
Bucket state is learned from the `X-RateLimit-*` headers Discord
actually sends; a global 429 pauses every route, and retries are
bounded rather than hopeful.

{octicon}`plug;1em;sd-text-primary` **Gateway.**
Heartbeat with zombie detection, session resume, exponential
backoff with jitter, and fatal close codes that stop instead of
reconnecting forever. A malformed payload is routed to `on_error`
instead of killing the loop.

{octicon}`package;1em;sd-text-primary` **Models.**
Immutable, with unknown fields preserved in `raw`. A field Discord
adds on deploy day is data, not a crash.

{octicon}`git-branch;1em;sd-text-primary` **Sharding.**
One shard by default. A count, explicit ids, or
`shard_count="recommended"` is an explicit choice, with
max-concurrency identify buckets and guild-to-shard routing.

{octicon}`bug;1em;sd-text-primary` **Errors.**
Typed errors (`HTTPError` with the Discord code, `RateLimited`,
`GatewayError`), and handler errors route to `on_error` so one bad
handler does not take the gateway down with it.

{octicon}`beaker;1em;sd-text-primary` **Testing.**
Transport and clock are injectable, so the whole test suite runs
offline against recorded shapes instead of a live token.

{octicon}`history;1em;sd-text-primary` **API currency.**
Discord API v10, including channel obfuscation
(`CHANNEL_OBFUSCATED`) detected by flag rather than by a missing
channel list being read as a deletion.

## Writing documentation

- **Markdown** (`.md`, MyST) for prose and explanations, like this
  page: headings, tables, code fences, and
  `:::{directive}` blocks for cards and admonitions.
- **reStructuredText** (`.rst`) for the API reference: one file per
  class under `docs/api/`, generated from docstrings by
  `autoclass`.
- **Icons** are Octicons through the sphinx-design role, written
  {octicon}`book;1em;sd-text-primary` like this in either format:
  `` {octicon}`book;1em;sd-text-primary` `` in Markdown, or the
  equivalent `:octicon:` role in reStructuredText. Use one icon per
  explanation, next to the term it explains; an icon that repeats
  the heading text adds nothing.
