# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""REST client for Discord API v10."""

from __future__ import annotations

import asyncio
import json as json_module
import ssl
import typing
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from discoherence._token import normalize_bot_token
from discoherence._version import __version__
from discoherence.components import ActionRow, Poll, TopLevelComponent, validate_rows, validate_v2
from discoherence.errors import HTTPError, RateLimited
from discoherence.models import Application, Channel, Embed, Guild, Json, Message, User
from discoherence.ratelimit import RateLimiter
from discoherence.routes import Route
from discoherence.routes import route as lookup_route
from discoherence.snowflake import Snowflake

API_BASE = "https://discord.com/api/v10"


@dataclass(frozen=True, slots=True)
class File:
    """One multipart upload part."""

    filename: str
    data: bytes
    content_type: str = "application/octet-stream"
    description: str | None = None

    def __post_init__(self) -> None:
        if not self.filename:
            raise ValueError("file filename must not be empty")
        if self.description is not None and len(self.description) > 1024:
            raise ValueError("file description exceeds 1024 characters")


class RESTClient:
    """Typed REST surface. Transport is injectable for offline tests.

    Environment proxy settings are ignored unless ``trust_env`` is set;
    pass ``proxy`` for an explicit proxy. Construction therefore does
    not depend on proxy variables in the process environment.
    """

    def __init__(
        self,
        token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        limiter: RateLimiter | None = None,
        max_rate_limit_retries: int = 3,
        proxy: str | httpx.Proxy | httpx.URL | None = None,
        trust_env: bool = False,
        verify: bool | str | ssl.SSLContext = True,
    ) -> None:
        self._limiter = limiter or RateLimiter()
        self._max_retries = max_rate_limit_retries
        self._http = httpx.AsyncClient(
            base_url=API_BASE,
            transport=transport,
            proxy=proxy,
            trust_env=trust_env,
            verify=verify,
            headers={
                "Authorization": f"Bot {normalize_bot_token(token)}",
                "User-Agent": (
                    f"DiscordBot (https://github.com/Reim-developer/discoherence, {__version__})"
                ),
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(30.0),
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> RESTClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def call(
        self,
        operation: str | Route,
        *,
        path_params: Mapping[str, Any] | None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
        files: Sequence[File] | None = None,
        reason: str | None = None,
    ) -> Any:
        """Call any operation in the official v10 registry by id.

        This is the full-coverage surface: all 250 stable operations
        are callable here with path-parameter validation, whether or
        not a typed convenience method wraps them yet.
        """
        spec = lookup_route(operation) if isinstance(operation, str) else operation
        unknown_query = [name for name in (params or {}) if name not in spec.query_params]
        if unknown_query:
            raise ValueError(f"{spec.operation_id} unknown query parameters: {unknown_query}")
        if json is not None and not spec.has_body:
            raise ValueError(f"{spec.operation_id} does not accept a request body")
        return await self.request(
            spec.method,
            spec.render(**dict(path_params or {})),
            json=typing.cast("Any", json),
            params=params,
            files=files,
            reason=reason,
            bucket_key=f"{spec.method} {spec.path}",
        )

    async def request(
        self,
        method: str,
        route: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        files: Sequence[File] | None = None,
        reason: str | None = None,
        bucket_key: str | None = None,
    ) -> Any:
        """One API call with bucket limiting and bounded 429 retries.

        ``files`` switches the request to multipart form data with a
        ``payload_json`` part, as Discord requires for uploads.
        ``reason`` sets the audit-log reason header.
        """
        attempt = 0
        key = bucket_key or route
        while True:
            await self._limiter.acquire(key)
            headers: dict[str, str] = {}
            if reason is not None:
                headers["X-Audit-Log-Reason"] = reason
            if files:
                payload: Json = {**json} if isinstance(json, dict) else {}  # pyright: ignore[reportUnknownArgumentType]
                payload["attachments"] = [
                    {
                        "id": index,
                        "filename": file.filename,
                        **(
                            {"description": file.description}
                            if file.description is not None
                            else {}
                        ),
                    }
                    for index, file in enumerate(files)
                ]
                multipart: dict[str, Any] = {
                    "payload_json": (None, json_module.dumps(payload), "application/json")
                }
                for index, file in enumerate(files):
                    multipart[f"files[{index}]"] = (
                        file.filename,
                        file.data,
                        file.content_type,
                    )
                response = await self._http.request(
                    method, route, params=params, files=multipart, headers=headers
                )
            else:
                body_value: Any = typing.cast("object", json)
                response = await self._http.request(
                    method,
                    route,
                    json=body_value,
                    params=params,
                    headers=headers,
                )
            self._limiter.update(key, response.headers)
            if response.status_code == 429:
                body: Json = response.json() if response.content else {}
                retry_after = float(body.get("retry_after", 1.0))
                is_global = bool(body.get("global", False))
                if is_global:
                    self._limiter.pause_global(retry_after)
                else:
                    self._limiter.pause_route(key, retry_after)
                attempt += 1
                if attempt > self._max_retries:
                    raise RateLimited(retry_after, global_=is_global)
                await asyncio.sleep(retry_after)
                continue
            if response.status_code >= 400:
                body = response.json() if response.content else {}
                raise HTTPError(
                    response.status_code,
                    body.get("code"),
                    str(body.get("message", response.reason_phrase)),
                )
            if response.status_code == 204 or not response.content:
                return None
            if "application/json" in response.headers.get("content-type", ""):
                return response.json()
            return response.content

    # -- users / application -------------------------------------------------
    async def get_current_user(self) -> User:
        return User.from_json(await self.request("GET", "/users/@me"))

    async def get_user(self, user_id: Snowflake) -> User:
        return User.from_json(await self.request("GET", f"/users/{user_id}"))

    async def list_current_user_guilds(
        self,
        *,
        before: Snowflake | None = None,
        after: Snowflake | None = None,
        limit: int = 200,
        shard: int | None = None,
        with_counts: bool = False,
    ) -> list[Guild]:
        """Partial guilds the bot belongs to, in Discord's order.

        ``limit`` is validated locally against Discord's 1-200 range.
        ``shard`` is required by Discord only for large bot sharding.
        """
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if shard is not None and shard < 0:
            raise ValueError("shard must be non-negative")
        params: dict[str, Any] = {"limit": limit, "with_counts": with_counts}
        if before is not None:
            params["before"] = str(before)
        if after is not None:
            params["after"] = str(after)
        if shard is not None:
            params["shard"] = shard
        rows: list[Json] = await self.request("GET", "/users/@me/guilds", params=params)
        return [Guild.from_json(row) for row in rows]

    async def get_gateway_bot(self) -> Json:
        result: Json = await self.request("GET", "/gateway/bot")
        return result

    # -- guilds / channels ---------------------------------------------------
    async def get_guild(self, guild_id: Snowflake) -> Guild:
        return Guild.from_json(await self.request("GET", f"/guilds/{guild_id}"))

    async def get_channel(self, channel_id: Snowflake) -> Channel:
        return Channel.from_json(await self.request("GET", f"/channels/{channel_id}"))

    async def list_guild_channels(self, guild_id: Snowflake) -> list[Channel]:
        """Channels visible to the bot.

        Since 2026-11-16 Discord omits channels without VIEW_CHANNEL
        from this response; absence does not mean deletion.
        """
        rows: list[Json] = await self.request("GET", f"/guilds/{guild_id}/channels")
        return [Channel.from_json(r) for r in rows]

    # -- messages ------------------------------------------------------------
    async def send_message(
        self,
        channel_id: Snowflake,
        content: str | None = None,
        *,
        embeds: list[Embed] | None = None,
        components: Sequence[ActionRow] | None = None,
        reply_to: Snowflake | None = None,
        suppress_notifications: bool = False,
        files: Sequence[File] | None = None,
        poll: Poll | None = None,
        components_v2: Sequence[TopLevelComponent] | None = None,
    ) -> Message:
        if content is not None and len(content) > 2000:
            raise ValueError("message content exceeds 2000 characters")
        body: Json = {}
        if content is not None:
            body["content"] = content
        if embeds:
            if len(embeds) > 10:
                raise ValueError("at most 10 embeds per message")
            body["embeds"] = [e.to_json() for e in embeds]
        if components:
            validate_rows(components)
            body["components"] = [row.to_json() for row in components]
        if poll is not None:
            if components_v2:
                raise ValueError("polls cannot combine with components v2")
            body["poll"] = poll.to_json()
        if components_v2:
            validate_v2(components_v2)
            body["components"] = [component.to_json() for component in components_v2]
            body["flags"] = int(body.get("flags", 0)) | (1 << 15)  # pyright: ignore[reportUnknownArgumentType]
        if reply_to is not None:
            body["message_reference"] = {"message_id": str(reply_to)}
        if suppress_notifications:
            body["flags"] = int(body.get("flags", 0)) | (1 << 12)  # pyright: ignore[reportUnknownArgumentType]
        return Message.from_json(
            await self.request("POST", f"/channels/{channel_id}/messages", json=body, files=files)
        )

    async def edit_message(
        self, channel_id: Snowflake, message_id: Snowflake, content: str
    ) -> Message:
        return Message.from_json(
            await self.request(
                "PATCH",
                f"/channels/{channel_id}/messages/{message_id}",
                json={"content": content},
            )
        )

    async def delete_message(self, channel_id: Snowflake, message_id: Snowflake) -> None:
        await self.request("DELETE", f"/channels/{channel_id}/messages/{message_id}")

    async def get_message(self, channel_id: Snowflake, message_id: Snowflake) -> Message:
        return Message.from_json(
            await self.request("GET", f"/channels/{channel_id}/messages/{message_id}")
        )

    async def add_reaction(self, channel_id: Snowflake, message_id: Snowflake, emoji: str) -> None:
        from urllib.parse import quote

        await self.request(
            "PUT",
            f"/channels/{channel_id}/messages/{message_id}/reactions/{quote(emoji, safe='')}/@me",
        )

    # -- application / commands ----------------------------------------------
    async def get_current_application(self) -> Application:
        return Application.from_json(await self.request("GET", "/applications/@me"))

    async def bulk_overwrite_global_commands(
        self, application_id: Snowflake, commands: Sequence[Json]
    ) -> list[Json]:
        """Replace every global application command in one PUT."""
        result: list[Json] = await self.request(
            "PUT", f"/applications/{application_id}/commands", json=list(commands)
        )
        return result

    async def bulk_overwrite_guild_commands(
        self, application_id: Snowflake, guild_id: Snowflake, commands: Sequence[Json]
    ) -> list[Json]:
        """Replace every guild application command in one PUT."""
        result: list[Json] = await self.request(
            "PUT",
            f"/applications/{application_id}/guilds/{guild_id}/commands",
            json=list(commands),
        )
        return result

    # -- interactions --------------------------------------------------------
    async def create_interaction_response(
        self, interaction_id: Snowflake, token: str, body: Json
    ) -> None:
        await self.request("POST", f"/interactions/{interaction_id}/{token}/callback", json=body)

    async def create_followup_message(
        self, application_id: Snowflake, token: str, body: Json
    ) -> Message:
        return Message.from_json(
            await self.request("POST", f"/webhooks/{application_id}/{token}", json=body)
        )

    async def edit_original_interaction_response(
        self, application_id: Snowflake, token: str, body: Json
    ) -> Message:
        return Message.from_json(
            await self.request(
                "PATCH", f"/webhooks/{application_id}/{token}/messages/@original", json=body
            )
        )
