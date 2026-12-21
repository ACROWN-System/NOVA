"""Authenticated, allowlisted Slack Events API request verification.

This module verifies inbound Slack signatures and normalizes a narrow set of
message lifecycle events. It does not host an HTTP server, subscribe an app,
persist event receipts, or mutate the knowledge store.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import time
from typing import Any, Mapping, Iterable

from .slack_source import SlackConversationRef, _slack_timestamp, _identifier, _iso_from_slack

MAX_EVENT_BODY_BYTES = 1_048_576
MAX_CLOCK_SKEW_SECONDS = 300
_EVENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_SIGNATURE_RE = re.compile(r"^v0=[0-9a-f]{64}$")
_TIMESTAMP_RE = re.compile(r"^[0-9]{9,12}$")


class SlackSignatureError(PermissionError):
    """The inbound request failed Slack signing-secret authentication."""


class SlackEventError(ValueError):
    """An authenticated Slack event did not meet the configured scope/shape."""


def _strict_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise SlackEventError("Slack event JSON contains duplicate object keys.")
        result[key] = value
    return result


def verify_slack_signature(
    raw_body: bytes,
    headers: Mapping[str, str],
    signing_secret: str,
    *,
    now_epoch: int | float | None = None,
    max_clock_skew_seconds: int = MAX_CLOCK_SKEW_SECONDS,
) -> int:
    """Verify Slack v0 HMAC-SHA256 signature over raw request bytes.

    Returns the signed Unix timestamp. Header names are case-insensitive.
    The caller must supply raw bytes before JSON/form parsing.
    """
    if not isinstance(raw_body, bytes):
        raise TypeError("raw_body must be the original request bytes.")
    if len(raw_body) > MAX_EVENT_BODY_BYTES:
        raise SlackSignatureError("Slack event body exceeds the configured size limit.")
    if not isinstance(signing_secret, str) or not signing_secret:
        raise ValueError("signing_secret must be a non-empty string.")
    if (
        isinstance(max_clock_skew_seconds, bool)
        or not isinstance(max_clock_skew_seconds, int)
        or not 1 <= max_clock_skew_seconds <= 3600
    ):
        raise ValueError("max_clock_skew_seconds must be between 1 and 3600.")

    normalized_headers: dict[str, str] = {}
    for key, value in headers.items():
        if isinstance(key, str) and isinstance(value, str):
            normalized_headers[key.casefold()] = value.strip()
    timestamp_text = normalized_headers.get("x-slack-request-timestamp")
    signature = normalized_headers.get("x-slack-signature")
    if not timestamp_text or not _TIMESTAMP_RE.fullmatch(timestamp_text):
        raise SlackSignatureError("Slack request timestamp header is missing or invalid.")
    if not signature or not _SIGNATURE_RE.fullmatch(signature):
        raise SlackSignatureError("Slack request signature header is missing or invalid.")

    timestamp = int(timestamp_text)
    current = time.time() if now_epoch is None else now_epoch
    if isinstance(current, bool) or not isinstance(current, (int, float)):
        raise ValueError("now_epoch must be a numeric Unix timestamp.")
    if abs(float(current) - timestamp) > max_clock_skew_seconds:
        raise SlackSignatureError("Slack request timestamp is outside the replay-protection window.")

    basestring = b"v0:" + timestamp_text.encode("ascii") + b":" + raw_body
    digest = hmac.new(signing_secret.encode("utf-8"), basestring, hashlib.sha256).hexdigest()
    expected = "v0=" + digest
    if not hmac.compare_digest(expected, signature):
        raise SlackSignatureError("Slack request signature did not match the signing secret.")
    return timestamp


@dataclass(frozen=True)
class SlackWebhookDelivery:
    """A verified and allowlisted lifecycle event, ready for an idempotent consumer."""

    kind: str
    team_id: str
    event_id: str | None = None
    event_time: str | None = None
    conversation_id: str | None = None
    message_ts: str | None = None
    actor_id: str | None = None
    message_json: str | None = None
    challenge: str | None = None

    @property
    def message(self) -> dict[str, Any] | None:
        if self.message_json is None:
            return None
        value = json.loads(self.message_json)
        return value if isinstance(value, dict) else None


class SlackEventReceiver:
    """Signature verifier with explicit team and conversation allowlists.

    Supported payloads:
      - url_verification challenge
      - event_callback / message
      - event_callback / message_changed
      - event_callback / message_deleted

    Other event types fail closed. Event IDs are returned for a durable
    downstream deduplication journal; this receiver itself is stateless.
    """

    def __init__(
        self,
        signing_secret: str,
        *,
        allowed_team_ids: Iterable[str],
        conversations: Iterable[SlackConversationRef],
        now_factory=None,
        max_clock_skew_seconds: int = MAX_CLOCK_SKEW_SECONDS,
        max_body_bytes: int = MAX_EVENT_BODY_BYTES,
    ) -> None:
        if not isinstance(signing_secret, str) or not signing_secret:
            raise ValueError("signing_secret must be a non-empty string.")
        teams = frozenset(_identifier(item, "team_id", limit=64) for item in allowed_team_ids)
        if not teams or any(not re.fullmatch(r"T[A-Z0-9]{5,31}", item) for item in teams):
            raise ValueError("allowed_team_ids must contain at least one exact Slack team ID.")
        refs = tuple(conversations)
        if not refs or any(not isinstance(item, SlackConversationRef) for item in refs):
            raise ValueError("conversations must contain exact SlackConversationRef allowlist entries.")
        if len({item.conversation_id for item in refs}) != len(refs):
            raise ValueError("conversation allowlist contains duplicate IDs.")
        if isinstance(max_body_bytes, bool) or not isinstance(max_body_bytes, int) or not 1024 <= max_body_bytes <= MAX_EVENT_BODY_BYTES:
            raise ValueError(f"max_body_bytes must be between 1024 and {MAX_EVENT_BODY_BYTES}.")
        if (
            isinstance(max_clock_skew_seconds, bool)
            or not isinstance(max_clock_skew_seconds, int)
            or not 1 <= max_clock_skew_seconds <= 3600
        ):
            raise ValueError("max_clock_skew_seconds must be between 1 and 3600.")

        self._secret = signing_secret
        self.allowed_team_ids = teams
        self._conversations = {item.conversation_id: item for item in refs}
        self.now_factory = now_factory or time.time
        self.max_clock_skew_seconds = max_clock_skew_seconds
        self.max_body_bytes = max_body_bytes

    def verify(self, raw_body: bytes, headers: Mapping[str, str]) -> SlackWebhookDelivery:
        if not isinstance(raw_body, bytes):
            raise TypeError("raw_body must be the original request bytes.")
        if len(raw_body) > self.max_body_bytes:
            raise SlackSignatureError("Slack event body exceeds the configured size limit.")
        now = self.now_factory()
        verify_slack_signature(
            raw_body,
            headers,
            self._secret,
            now_epoch=now,
            max_clock_skew_seconds=self.max_clock_skew_seconds,
        )
        try:
            payload = json.loads(raw_body.decode("utf-8"), object_pairs_hook=_strict_pairs)
        except SlackEventError:
            raise
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            raise SlackEventError("Slack event body is not valid UTF-8 JSON.") from None
        if not isinstance(payload, dict):
            raise SlackEventError("Slack event payload must be a JSON object.")

        payload_type = payload.get("type")
        if payload_type == "url_verification":
            challenge = payload.get("challenge")
            if not isinstance(challenge, str) or not challenge or len(challenge) > 4096:
                raise SlackEventError("Slack URL verification challenge is invalid.")
            team_id = payload.get("team_id")
            if not isinstance(team_id, str) or team_id not in self.allowed_team_ids:
                raise SlackEventError("Slack URL verification team is outside the allowlist.")
            return SlackWebhookDelivery(kind="url_verification", team_id=team_id, challenge=challenge)

        if payload_type != "event_callback":
            raise SlackEventError("Slack request type is not supported.")
        team_id = payload.get("team_id")
        if not isinstance(team_id, str) or team_id not in self.allowed_team_ids:
            raise SlackEventError("Slack event team is outside the allowlist.")
        event_id = payload.get("event_id")
        if not isinstance(event_id, str) or not _EVENT_ID_RE.fullmatch(event_id):
            raise SlackEventError("Slack event_id is missing or invalid.")
        event_time = payload.get("event_time")
        if isinstance(event_time, bool) or not isinstance(event_time, int) or event_time <= 0:
            raise SlackEventError("Slack event_time is missing or invalid.")
        event = payload.get("event")
        if not isinstance(event, dict) or event.get("type") != "message":
            raise SlackEventError("Slack event is not an allowed message lifecycle event.")

        subtype = event.get("subtype")
        if subtype in (None, "bot_message"):
            kind = "message"
            message = event
            timestamp_value = message.get("ts")
        elif subtype == "message_changed":
            kind = "message_changed"
            message = event.get("message")
            if not isinstance(message, dict):
                raise SlackEventError("Slack message_changed event has no current message object.")
            timestamp_value = message.get("ts")
        elif subtype == "message_deleted":
            kind = "message_deleted"
            message = None
            timestamp_value = event.get("deleted_ts")
        else:
            raise SlackEventError("Slack message subtype is not supported by this receiver.")

        conversation_id = event.get("channel")
        if not isinstance(conversation_id, str) or conversation_id not in self._conversations:
            raise SlackEventError("Slack event conversation is outside the explicit allowlist.")
        message_ts = _slack_timestamp(timestamp_value, "event message timestamp")
        actor_id = None
        if isinstance(message, dict) and isinstance(message.get("user"), str):
            actor_id = _identifier(message["user"], "event actor_id", limit=64)

        message_json = None
        if message is not None:
            # Retain canonical message JSON only for the downstream, explicitly
            # scoped processor; deletion events deliberately carry no old body.
            message_json = json.dumps(
                message, ensure_ascii=False, allow_nan=False,
                sort_keys=True, separators=(",", ":"),
            )
            if len(message_json.encode("utf-8")) > MAX_EVENT_BODY_BYTES:
                raise SlackEventError("Slack message object exceeds the configured size limit.")

        return SlackWebhookDelivery(
            kind=kind,
            team_id=team_id,
            event_id=event_id,
            event_time=_iso_from_slack(str(event_time), "event_time"),
            conversation_id=conversation_id,
            message_ts=message_ts,
            actor_id=actor_id,
            message_json=message_json,
        )


__all__ = [
    "SlackEventError",
    "SlackEventReceiver",
    "SlackSignatureError",
    "SlackWebhookDelivery",
    "verify_slack_signature",
]
