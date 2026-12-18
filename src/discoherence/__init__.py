# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""discoherence: a typed-first Python library for the Discord API."""

from discoherence._version import __version__
from discoherence.app_commands import Option, OptionType, SlashCommand, slash_command
from discoherence.cache import BoundedCache, Cache, CachePolicy
from discoherence.client import Client
from discoherence.errors import (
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
from discoherence.models import Channel, Embed, Guild, Member, Message, Role, User
from discoherence.rest import RESTClient
from discoherence.snowflake import Snowflake

__all__ = [
    "BoundedCache",
    "Cache",
    "CacheMiss",
    "CachePolicy",
    "Channel",
    "ChannelFlags",
    "ChannelType",
    "Client",
    "DiscoherenceError",
    "Embed",
    "GatewayError",
    "Guild",
    "HTTPError",
    "Intents",
    "Member",
    "Message",
    "MessageFlags",
    "Option",
    "OptionType",
    "Permissions",
    "RESTClient",
    "RateLimited",
    "Role",
    "SlashCommand",
    "Snowflake",
    "User",
    "__version__",
    "slash_command",
]
