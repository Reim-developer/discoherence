Examples
========

Every example is a complete program in the ``examples/`` directory of
the repository. This page includes those files verbatim, so the code
shown here is the code that is compiled, type-checked, and imported by
the test suite.

Bot examples read the token from the ``DISCORD_TOKEN`` environment
variable. Never commit a token to source control.

Ping bot
--------

Gateway events and a message reply. Requires the ``MESSAGE_CONTENT``
privileged intent, enabled in the Discord developer portal.

.. literalinclude:: ../examples/ping_bot.py
   :language: python
   :linenos:

Slash commands, buttons, and modals
-----------------------------------

A slash command declared from its typed signature, a button handler, and
a modal submit handler. Commands are synced on ready.

.. literalinclude:: ../examples/slash_bot.py
   :language: python
   :linenos:

Prefix commands
---------------

Typed prefix commands with aliases and a remainder argument. Requires
the ``MESSAGE_CONTENT`` privileged intent.

.. literalinclude:: ../examples/prefix_bot.py
   :language: python
   :linenos:

Autocomplete and context menus
------------------------------

An autocomplete handler returning at most 25 choices, and a user
context menu command.

.. literalinclude:: ../examples/autocomplete_bot.py
   :language: python
   :linenos:

HTTP interactions endpoint
--------------------------

Slash commands over signed HTTPS POSTs, with no gateway connection
and no bot token needed for the initial response. Requires the
``http`` extra and the application public key.

.. literalinclude:: ../examples/http_interactions.py
   :language: python
   :linenos:

Components without connecting
-----------------------------

Embed and component payloads are validated at construction. This
example runs offline and prints the JSON payload.

.. literalinclude:: ../examples/components.py
   :language: python
   :linenos:
