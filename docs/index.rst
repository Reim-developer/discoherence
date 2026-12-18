discoherence
============

A typed-first Python library for the Discord API (v10). The contract
is explicit: required intents, exact prefix matching, raw bot tokens,
and unknown interactions reported to ``on_error`` instead of answered
implicitly. Nothing user-facing is invented or stripped on the
caller's behalf.

.. code-block:: python

   import os

   from discoherence import Client, Intents, Message

   client = Client(intents=Intents.default() | Intents.MESSAGE_CONTENT)


   @client.event
   async def on_message(message: Message) -> None:
       if message.content == "!ping":
           await client.send_message(message.channel_id, "pong")


   client.run(os.environ["DISCORD_TOKEN"])

Install
-------

.. tab-set::

   .. tab-item:: uv

      .. code-block:: sh

         uv add discoherence
         uv add "discoherence[voice]"  # voice and DAVE

   .. tab-item:: pip

      .. code-block:: sh

         pip install discoherence
         pip install "discoherence[voice]"  # voice and DAVE

Python 3.12 or newer.

Design
------

.. grid:: 1 2 2 3
   :gutter: 3

   .. grid-item-card:: :octicon:`shield-check;1.1em;sd-text-primary` Explicit contract
      :link: api/Client
      :link-type: doc

      Required intents and command descriptions; exact prefixes;
      no implicit stripping, answering, or defaults invented for you.

   .. grid-item-card:: :octicon:`database;1.1em;sd-text-primary` Bounded cache
      :link: api/CachePolicy
      :link-type: doc

      LRU per entity kind, configured by ``CachePolicy``. Memory is
      a limit, not a surprise.

   .. grid-item-card:: :octicon:`globe;1.1em;sd-text-primary` Full API coverage
      :link: api/RESTClient
      :link-type: doc

      All 250 official v10 operations in the route registry and
      all 82 gateway receive events.

   .. grid-item-card:: :octicon:`terminal;1.1em;sd-text-primary` Typed commands
      :link: api/SlashCommand
      :link-type: doc

      Slash, context-menu, autocomplete, and prefix commands are
      declared from their typed signatures; the signature is the
      schema.

   .. grid-item-card:: :octicon:`apps;1.1em;sd-text-primary` Components and modals
      :link: api/Button
      :link-type: doc

      Buttons, entity selects, Components V2 layout, and modern
      modal fields, validated against Discord limits at
      construction.

   .. grid-item-card:: :octicon:`broadcast;1.1em;sd-text-primary` Voice and DAVE
      :link: api/VoiceClient
      :link-type: doc

      Gateway v8, UDP media, AEAD transport, and DAVE end-to-end
      encryption through ``discoherence[voice]``.

.. toctree::
   :maxdepth: 2
   :caption: Documentation

   design
   examples
   api/index

Indices
-------

* :ref:`genindex`
* :ref:`modindex`
