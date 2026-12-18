# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""discoherence: a typed-first Python library for the Discord API."""

from discoherence._version import __version__
from discoherence.app_commands import Option, OptionType, SlashCommand, slash_command
from discoherence.cache import BoundedCache, Cache, CachePolicy
from discoherence.client import Client
from discoherence.components import (
    ActionRow,
    Button,
    ButtonStyle,
    ComponentType,
    Modal,
    PartialEmoji,
    SelectOption,
    StringSelect,
    TextInput,
    TextInputStyle,
)
from discoherence.errors import (
    AlreadyRespondedError,
    CacheMiss,
    DiscoherenceError,
    GatewayError,
    HTTPError,
    RateLimited,
)
from discoherence.flags import (
    ChannelFlags,
    ChannelType,
    Intents,
    MessageFlags,
    Permissions,
)
from discoherence.interactions import (
    Interaction,
    InteractionResponse,
    InteractionResponseType,
    InteractionType,
)
from discoherence.models import Application, Channel, Embed, Guild, Member, Message, Role, User
from discoherence.rest import RESTClient
from discoherence.snowflake import Snowflake

__all__ = [
    "ActionRow",
    "AlreadyRespondedError",
    "Application",
    "BoundedCache",
    "Button",
    "ButtonStyle",
    "Cache",
    "CacheMiss",
    "CachePolicy",
    "Channel",
    "ChannelFlags",
    "ChannelType",
    "Client",
    "ComponentType",
    "DiscoherenceError",
    "Embed",
    "GatewayError",
    "Guild",
    "HTTPError",
    "Intents",
    "Interaction",
    "InteractionResponse",
    "InteractionResponseType",
    "InteractionType",
    "Member",
    "Message",
    "MessageFlags",
    "Modal",
    "Option",
    "OptionType",
    "PartialEmoji",
    "Permissions",
    "RESTClient",
    "RateLimited",
    "Role",
    "SelectOption",
    "SlashCommand",
    "Snowflake",
    "StringSelect",
    "TextInput",
    "TextInputStyle",
    "User",
    "__version__",
    "slash_command",
]
