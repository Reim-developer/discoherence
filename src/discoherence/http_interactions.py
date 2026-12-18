# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""HTTP interactions: signed delivery without a gateway connection.

Discord can deliver interactions as HTTPS POSTs to an Interactions
Endpoint URL instead of over the gateway. Every request carries an
Ed25519 signature (``X-Signature-Ed25519``) over the timestamp
(``X-Signature-Timestamp``) concatenated with the raw body, verified
against the application public key. The initial response travels in
the HTTP response body, so no bot token is needed to answer; the
token is still required for REST calls such as followups.

Verification uses PyNaCl, installed by the ``http`` extra:
``uv add "discoherence[http]"``.
"""

from __future__ import annotations

from dataclasses import dataclass

from discoherence.models import Json


@dataclass(frozen=True, slots=True)
class HttpInteractionResult:
    """Outcome of one HTTP interaction request.

    ``status`` is the HTTP status to return and ``body`` the JSON
    response body, or ``None`` for an empty body. A ``401`` means the
    signature did not verify and no handler ran; a ``400`` means the
    signed body was not a JSON object. A ``200`` with ``body=None``
    means the handler produced no initial response; unknown commands
    are reported to ``on_error`` and are never answered implicitly.
    """

    status: int
    body: Json | None = None


def verify_interaction_signature(
    public_key: str,
    signature: str | None,
    timestamp: str | None,
    body: bytes,
) -> bool:
    """Verify one Discord HTTP interaction signature.

    ``public_key`` is the application public key from the developer
    portal (hex), ``signature`` and ``timestamp`` are the
    ``X-Signature-Ed25519`` and ``X-Signature-Timestamp`` header
    values, and ``body`` is the raw request body exactly as received.
    Missing or malformed values verify as ``False``; Discord expects
    a ``401`` answer for those, including its routine invalid
    signature checks.
    """
    if signature is None or timestamp is None:
        return False
    try:
        from nacl.exceptions import BadSignatureError
        from nacl.signing import VerifyKey
    except ImportError as exc:
        raise RuntimeError(
            'HTTP interactions require PyNaCl; install the "http" extra: '
            'uv add "discoherence[http]"'
        ) from exc
    try:
        verify_key = VerifyKey(bytes.fromhex(public_key))
        verify_key.verify(timestamp.encode() + body, bytes.fromhex(signature))
    except (BadSignatureError, ValueError):
        return False
    return True
