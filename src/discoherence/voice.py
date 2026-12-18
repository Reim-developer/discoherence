# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Voice gateway v8, UDP transport, and DAVE end-to-end encryption.

DAVE is mandatory for Discord voice since 2026-03-01. The MLS state
machine is delegated to the optional ``davey`` package (the same
library discord.py uses); this module owns the wire protocol around
it: binary DAVE opcodes, transitions, RTP framing, and the AEAD
transport modes. Install with ``discoherence[voice]``.
"""

from __future__ import annotations

import asyncio
import json
import random
import struct
import typing
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager, suppress
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from discoherence.errors import GatewayError
from discoherence.models import Json, Member
from discoherence.snowflake import Snowflake


class VoiceOpcode(IntEnum):
    IDENTIFY = 0
    SELECT_PROTOCOL = 1
    READY = 2
    HEARTBEAT = 3
    SESSION_DESCRIPTION = 4
    SPEAKING = 5
    HEARTBEAT_ACK = 6
    RESUME = 7
    HELLO = 8
    RESUMED = 9
    CLIENT_DISCONNECT = 13
    DAVE_PREPARE_TRANSITION = 21
    DAVE_EXECUTE_TRANSITION = 22
    DAVE_TRANSITION_READY = 23
    DAVE_PREPARE_EPOCH = 24
    DAVE_MLS_EXTERNAL_SENDER = 25
    DAVE_MLS_KEY_PACKAGE = 26
    DAVE_MLS_PROPOSALS = 27
    DAVE_MLS_COMMIT_WELCOME = 28
    DAVE_MLS_ANNOUNCE_COMMIT_TRANSITION = 29
    DAVE_MLS_WELCOME = 30
    DAVE_MLS_INVALID_COMMIT_WELCOME = 31


@dataclass(frozen=True, slots=True)
class VoiceState:
    guild_id: Snowflake | None
    channel_id: Snowflake | None
    user_id: Snowflake
    session_id: str
    deaf: bool = False
    mute: bool = False
    self_deaf: bool = False
    self_mute: bool = False
    self_stream: bool = False
    self_video: bool = False
    suppress: bool = False
    member: Member | None = None
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def from_json(cls, raw: Json) -> VoiceState:
        member_raw = raw.get("member")
        return cls(
            guild_id=Snowflake.parse(raw["guild_id"]) if raw.get("guild_id") else None,
            channel_id=Snowflake.parse(raw["channel_id"]) if raw.get("channel_id") else None,
            user_id=Snowflake.parse(raw["user_id"]),
            session_id=str(raw.get("session_id", "")),
            deaf=bool(raw.get("deaf", False)),
            mute=bool(raw.get("mute", False)),
            self_deaf=bool(raw.get("self_deaf", False)),
            self_mute=bool(raw.get("self_mute", False)),
            self_stream=bool(raw.get("self_stream", False)),
            self_video=bool(raw.get("self_video", False)),
            suppress=bool(raw.get("suppress", False)),
            member=Member.from_json(member_raw) if isinstance(member_raw, dict) else None,  # pyright: ignore[reportUnknownArgumentType]
            raw=raw,
        )


@dataclass(frozen=True, slots=True)
class VoiceServer:
    guild_id: Snowflake | None
    token: str = field(repr=False)
    endpoint: str | None = None

    @classmethod
    def from_json(cls, raw: Json) -> VoiceServer:
        return cls(
            guild_id=Snowflake.parse(raw["guild_id"]) if raw.get("guild_id") else None,
            token=str(raw["token"]),
            endpoint=str(raw["endpoint"]) if raw.get("endpoint") else None,
        )


def parse_voice_binary(data: bytes) -> tuple[int | None, VoiceOpcode, bytes]:
    """Parse a server binary frame: optional seq, opcode, payload."""
    if len(data) < 3:
        raise GatewayError("voice binary frame too short")
    sequence = struct.unpack(">H", data[:2])[0]
    return sequence, VoiceOpcode(data[2]), data[3:]


def build_voice_binary(opcode: VoiceOpcode, payload: bytes) -> bytes:
    """Build a client binary frame: opcode byte plus payload."""
    return bytes([int(opcode)]) + payload


def ip_discovery_packet(ssrc: int) -> bytes:
    return struct.pack(">HHI", 1, 70, ssrc) + bytes(64)


def parse_ip_discovery(data: bytes) -> tuple[str, int]:
    if len(data) < 74:
        raise GatewayError("IP discovery response too short")
    address = data[8:72].split(b"\x00", 1)[0].decode()
    port = struct.unpack(">H", data[72:74])[0]
    return address, port


@dataclass(slots=True)
class RtpSender:
    """RTP framing plus AEAD transport encryption for Opus frames."""

    ssrc: int
    secret_key: bytes = field(repr=False)
    mode: str = "aead_xchacha20_poly1305_rtpsize"
    sequence: int = field(default_factory=lambda: random.randint(0, 65535))  # noqa: S311
    timestamp: int = field(default_factory=lambda: random.randint(0, 2**32 - 1))  # noqa: S311
    _nonce_counter: int = 0

    def packet(self, opus_frame: bytes) -> bytes:
        header = struct.pack(">BBHII", 0x80, 0x78, self.sequence, self.timestamp, self.ssrc)
        self.sequence = (self.sequence + 1) % 65536
        self.timestamp = (self.timestamp + 960) % (2**32)
        self._nonce_counter += 1
        counter = struct.pack(">I", self._nonce_counter)
        if self.mode == "aead_xchacha20_poly1305_rtpsize":
            try:
                from nacl.secret import Aead
            except ImportError as exc:
                raise GatewayError(
                    "voice transport requires PyNaCl; install discoherence[voice]"
                ) from exc
            nonce = counter + bytes(20)
            encrypted = Aead(self.secret_key).encrypt(opus_frame, header, nonce)
            return header + encrypted.ciphertext + counter
        if self.mode == "aead_aes256_gcm_rtpsize":
            try:
                from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            except ImportError as exc:
                raise GatewayError(
                    "AES-GCM voice transport requires cryptography; install discoherence[voice]"
                ) from exc
            nonce = counter + bytes(8)
            encrypted = AESGCM(self.secret_key).encrypt(nonce, opus_frame, header)
            return header + encrypted + counter
        raise GatewayError(f"unsupported voice encryption mode: {self.mode}")


type VoiceConnector = Callable[[str], AbstractAsyncContextManager[Any]]
type SpeakingHandler = Callable[[Snowflake, int, int], Awaitable[None]]


@dataclass(slots=True)
class VoiceClient:
    """One voice connection: gateway websocket plus UDP media."""

    guild_id: Snowflake
    channel_id: Snowflake
    user_id: Snowflake
    session_id: str
    server: VoiceServer
    connector: VoiceConnector | None = None
    on_speaking: SpeakingHandler | None = None
    ssrc: int | None = None
    mode: str | None = None
    dave_protocol_version: int = 0
    _ws: Any = None
    _udp: asyncio.DatagramTransport | None = None
    _sender: RtpSender | None = None
    _dave: Any = None
    _ready: asyncio.Event = field(default_factory=asyncio.Event)
    _closed: bool = False
    _task: asyncio.Task[None] | None = None
    _speaking_users: dict[int, Snowflake] = field(default_factory=dict[int, Snowflake])

    @property
    def is_dave(self) -> bool:
        return self.dave_protocol_version > 0

    @property
    def ready(self) -> bool:
        return self._ready.is_set()

    def _max_dave_version(self) -> int:
        try:
            import davey
        except ImportError:
            return 0
        return int(davey.DAVE_PROTOCOL_VERSION)

    async def connect(self) -> None:
        if self.server.endpoint is None:
            raise GatewayError("voice server endpoint is not ready")
        self._task = asyncio.create_task(self._run())
        await self._ready.wait()

    async def _run(self) -> None:
        endpoint = typing.cast("str", self.server.endpoint)
        url = f"wss://{endpoint}/?v=8"
        connect: VoiceConnector = self.connector or self._default_connector
        async with connect(url) as ws:
            self._ws = ws
            await ws.send(
                json.dumps(
                    {
                        "op": int(VoiceOpcode.IDENTIFY),
                        "d": {
                            "server_id": str(self.guild_id),
                            "user_id": str(self.user_id),
                            "session_id": self.session_id,
                            "token": self.server.token,
                            "max_dave_protocol_version": self._max_dave_version(),
                        },
                    }
                )
            )
            heartbeat: asyncio.Task[None] | None = None
            try:
                async for raw in ws:
                    if isinstance(raw, bytes):
                        await self._handle_binary(raw)
                        continue
                    payload = typing.cast("Json", json.loads(raw))
                    opcode = VoiceOpcode(int(typing.cast("int", payload["op"])))
                    data = typing.cast("Json", payload.get("d") or {})
                    if opcode is VoiceOpcode.HELLO:
                        interval = float(typing.cast("float", data["heartbeat_interval"])) / 1000
                        heartbeat = asyncio.create_task(self._heartbeat(ws, interval))
                    elif opcode is VoiceOpcode.READY:
                        await self._handle_ready(ws, data)
                    elif opcode is VoiceOpcode.SESSION_DESCRIPTION:
                        await self._handle_session_description(data)
                    elif opcode is VoiceOpcode.SPEAKING:
                        user_id = Snowflake.parse(data["user_id"])
                        ssrc = int(typing.cast("int", data["ssrc"]))
                        self._speaking_users[ssrc] = user_id
                        if self.on_speaking is not None:
                            await self.on_speaking(
                                user_id, ssrc, int(typing.cast("int", data.get("speaking", 0)))
                            )
                    elif opcode is VoiceOpcode.DAVE_PREPARE_TRANSITION:
                        await self._dave_prepare_transition(data)
                    elif opcode is VoiceOpcode.DAVE_EXECUTE_TRANSITION:
                        await self._dave_execute_transition(data)
                    elif opcode is VoiceOpcode.DAVE_PREPARE_EPOCH:
                        await self._dave_prepare_epoch(data)
            finally:
                self._ws = None
                if heartbeat is not None:
                    heartbeat.cancel()
                    with suppress(asyncio.CancelledError):
                        await heartbeat

    @staticmethod
    def _default_connector(url: str) -> AbstractAsyncContextManager[Any]:
        import websockets

        return websockets.connect(url)

    async def _heartbeat(self, ws: Any, interval: float) -> None:
        while not self._closed:
            await asyncio.sleep(interval)
            await ws.send(
                json.dumps(
                    {
                        "op": int(VoiceOpcode.HEARTBEAT),
                        "d": {"t": int(asyncio.get_running_loop().time() * 1000), "seq_ack": -1},
                    }
                )
            )

    async def _handle_ready(self, ws: Any, data: Json) -> None:
        self.ssrc = int(typing.cast("int", data["ssrc"]))
        modes = [str(mode) for mode in data.get("modes", [])]
        for preferred in ("aead_xchacha20_poly1305_rtpsize", "aead_aes256_gcm_rtpsize"):
            if preferred in modes:
                self.mode = preferred
                break
        if self.mode is None:
            raise GatewayError(f"no supported voice encryption mode in {modes}")
        address, port = await self._discover_ip(
            str(data["ip"]), int(typing.cast("int", data["port"]))
        )
        await ws.send(
            json.dumps(
                {
                    "op": int(VoiceOpcode.SELECT_PROTOCOL),
                    "d": {
                        "protocol": "udp",
                        "data": {"address": address, "port": port, "mode": self.mode},
                    },
                }
            )
        )

    async def _discover_ip(self, ip: str, port: int) -> tuple[str, int]:
        loop = asyncio.get_running_loop()
        future: asyncio.Future[tuple[str, int]] = loop.create_future()

        class Protocol(asyncio.DatagramProtocol):
            def datagram_received(self, data: bytes, addr: Any) -> None:  # noqa: ARG002
                if not future.done():
                    future.set_result(parse_ip_discovery(data))

        transport, _ = await loop.create_datagram_endpoint(Protocol, remote_addr=(ip, port))
        self._udp = transport
        transport.sendto(ip_discovery_packet(typing.cast("int", self.ssrc)))
        return await asyncio.wait_for(future, timeout=10)

    async def _handle_session_description(self, data: Json) -> None:
        self.mode = str(data["mode"])
        secret = bytes(int(byte) for byte in data["secret_key"])
        self._sender = RtpSender(
            ssrc=typing.cast("int", self.ssrc), secret_key=secret, mode=self.mode
        )
        self.dave_protocol_version = int(typing.cast("int", data.get("dave_protocol_version", 0)))
        if self.dave_protocol_version > 0:
            self._init_dave(self.dave_protocol_version)
            await self._send_key_package()
        self._ready.set()

    def _init_dave(self, version: int) -> None:
        try:
            import davey
        except ImportError as exc:
            raise GatewayError(
                "this channel requires DAVE end-to-end encryption; install discoherence[voice]"
            ) from exc
        self._dave = davey.DaveSession(version, int(self.user_id), int(self.channel_id))

    async def _send_binary(self, opcode: VoiceOpcode, payload: bytes) -> None:
        if self._ws is None:
            raise GatewayError("voice websocket is not connected")
        await self._ws.send(build_voice_binary(opcode, payload))

    async def _send_key_package(self) -> None:
        if self._dave is not None:
            await self._send_binary(
                VoiceOpcode.DAVE_MLS_KEY_PACKAGE,
                bytes(self._dave.get_serialized_key_package()),
            )

    async def _handle_binary(self, raw: bytes) -> None:
        _, opcode, payload = parse_voice_binary(raw)
        if self._dave is None and opcode not in {
            VoiceOpcode.DAVE_MLS_EXTERNAL_SENDER,
            VoiceOpcode.DAVE_MLS_PROPOSALS,
            VoiceOpcode.DAVE_MLS_ANNOUNCE_COMMIT_TRANSITION,
            VoiceOpcode.DAVE_MLS_WELCOME,
        }:
            return
        if opcode is VoiceOpcode.DAVE_MLS_EXTERNAL_SENDER:
            if self._dave is None:
                self._init_dave(max(1, self.dave_protocol_version))
            typing.cast("Any", self._dave).set_external_sender(payload)
            await self._send_key_package()
        elif opcode is VoiceOpcode.DAVE_MLS_PROPOSALS:
            if self._dave is None:
                return
            import davey

            operation = (
                davey.ProposalsOperationType.append
                if payload[:1] == b"\x00"
                else davey.ProposalsOperationType.revoke
            )
            result = self._dave.process_proposals(operation, payload[1:])
            if result is not None:
                await self._send_binary(
                    VoiceOpcode.DAVE_MLS_COMMIT_WELCOME,
                    bytes(result.commit) + bytes(result.welcome or b""),
                )
        elif opcode is VoiceOpcode.DAVE_MLS_ANNOUNCE_COMMIT_TRANSITION:
            if self._dave is None or len(payload) < 2:
                return
            transition_id = struct.unpack(">H", payload[:2])[0]
            try:
                self._dave.process_commit(payload[2:])
            except Exception:
                await self._send_binary(
                    VoiceOpcode.DAVE_MLS_INVALID_COMMIT_WELCOME,
                    struct.pack(">H", transition_id),
                )
                self._dave.reset()
                await self._send_key_package()
                return
            await self._transition_ready(transition_id)
        elif opcode is VoiceOpcode.DAVE_MLS_WELCOME:
            if self._dave is None or len(payload) < 2:
                return
            transition_id = struct.unpack(">H", payload[:2])[0]
            try:
                self._dave.process_welcome(payload[2:])
            except Exception:
                await self._send_binary(
                    VoiceOpcode.DAVE_MLS_INVALID_COMMIT_WELCOME,
                    struct.pack(">H", transition_id),
                )
                self._dave.reset()
                await self._send_key_package()
                return
            await self._transition_ready(transition_id)

    async def _transition_ready(self, transition_id: int) -> None:
        if self._ws is not None:
            await self._ws.send(
                json.dumps(
                    {
                        "op": int(VoiceOpcode.DAVE_TRANSITION_READY),
                        "d": {"transition_id": transition_id},
                    }
                )
            )

    async def _dave_prepare_transition(self, data: Json) -> None:
        transition_id = int(typing.cast("int", data["transition_id"]))
        version = int(typing.cast("int", data.get("protocol_version", 0)))
        if self._dave is not None:
            self._dave.prepare_transition(transition_id, version)
            if version == 0:
                self._dave.set_passthrough_mode(passthrough_mode=True, transition_expiry=10)
        await self._transition_ready(transition_id)

    async def _dave_execute_transition(self, data: Json) -> None:
        transition_id = int(typing.cast("int", data["transition_id"]))
        if self._dave is not None:
            self._dave.execute_transition(transition_id)
            self.dave_protocol_version = int(self._dave.protocol_version)

    async def _dave_prepare_epoch(self, data: Json) -> None:
        epoch = int(typing.cast("int", data.get("epoch", 1)))
        version = int(typing.cast("int", data.get("protocol_version", 0)))
        if epoch == 1:
            self.dave_protocol_version = version
            if version > 0:
                self._init_dave(version)
                await self._send_key_package()

    async def set_speaking(self, speaking: int = 1) -> None:
        if self._ws is None or self.ssrc is None:
            raise GatewayError("voice is not connected")
        await self._ws.send(
            json.dumps(
                {
                    "op": int(VoiceOpcode.SPEAKING),
                    "d": {"speaking": speaking, "delay": 0, "ssrc": self.ssrc},
                }
            )
        )

    async def send_opus(self, frame: bytes) -> None:
        """Send one 20 ms Opus frame, DAVE-encrypted when active."""
        if self._sender is None or self._udp is None:
            raise GatewayError("voice media is not ready")
        payload = frame
        if self._dave is not None and self.dave_protocol_version > 0:
            encrypted = self._dave.encrypt_opus(frame)
            if encrypted is None:
                raise GatewayError("DAVE session cannot encrypt yet")
            payload = bytes(encrypted)
        self._udp.sendto(self._sender.packet(payload))

    async def play_opus_frames(self, frames: Sequence[bytes]) -> None:
        """Play 20 ms Opus frames at realtime pace, then silence."""
        await self.set_speaking(1)
        loop = asyncio.get_running_loop()
        started = loop.time()
        try:
            for index, frame in enumerate(frames):
                await self.send_opus(frame)
                delay = started + (index + 1) * 0.02 - loop.time()
                if delay > 0:
                    await asyncio.sleep(delay)
            for _ in range(5):
                await self.send_opus(b"\xf8\xff\xfe")
                await asyncio.sleep(0.02)
        finally:
            await self.set_speaking(0)

    async def disconnect(self) -> None:
        self._closed = True
        if self._udp is not None:
            self._udp.close()
            self._udp = None
        if self._ws is not None:
            await self._ws.close()
        if self._task is not None:
            with suppress(asyncio.CancelledError):
                await self._task
            self._task = None
