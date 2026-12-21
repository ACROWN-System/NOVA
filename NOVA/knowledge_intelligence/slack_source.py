"""Read-only, resource-scoped Slack conversation adapter for NOVA.

The adapter never discovers or scans an entire workspace. Callers must name
exact conversation IDs and channel types, a bounded time window, and the
provider scopes they have independently verified. Raw Slack tokens are passed
only to the transport and are never persisted or logged.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import re
from typing import Any, Iterable, Mapping, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .ingest import KnowledgeRelation
from .records import AccessContext, KnowledgeRecord


SLACK_API_BASE = "https://slack.com/api"
MAX_CHECKPOINT_BYTES = 32 * 1024
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_CONVERSATIONS = 100
MAX_THREADS = 100
MAX_TEXT_BYTES = 8192
DEFAULT_TEXT_BYTES = 5000
DEFAULT_EXCERPT_BYTES = 1200
DEFAULT_PAGE_SIZE = 15

_CHANNEL_TYPES = frozenset({"public_channel", "private_channel", "im", "mpim"})
_CHANNEL_ID_RE = re.compile(r"^[CDG][A-Z0-9]{5,31}$")
_TS_RE = re.compile(r"^[0-9]{10}(?:\.[0-9]{1,6})?$")
_HISTORY_SCOPE = {
    "public_channel": "channels:history",
    "private_channel": "groups:history",
    "im": "im:history",
    "mpim": "mpim:history",
}


class SlackAPIError(RuntimeError):
    """Sanitized Slack API failure. Response bodies and credentials are not retained."""

    def __init__(
        self,
        error: str,
        *,
        status: int = 200,
        retry_after: str | None = None,
    ) -> None:
        self.error = error
        self.status = status
        self.retry_after = retry_after
        message = f"Slack API returned {error!r} (HTTP {status})."
        if retry_after:
            message += " Respect the Retry-After header before retrying."
        elif status == 429:
            message += " Stop requests and respect the platform rate limit."
        super().__init__(message)


@dataclass(frozen=True)
class SlackPage:
    data: Mapping[str, Any]
    headers: Mapping[str, str]


class SlackTransport(Protocol):
    def get(self, method: str, params: Mapping[str, str]) -> SlackPage:
        """Perform one authenticated, read-only Slack Web API GET request."""
        ...


def _slack_timestamp(value: str, field: str) -> str:
    """Accept an epoch timestamp or timezone-aware ISO timestamp."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty Slack timestamp or ISO-8601 value.")
    item = value.strip()
    if _TS_RE.fullmatch(item):
        if float(item) <= 0:
            raise ValueError(f"{field} must be a positive Slack timestamp.")
        seconds, _, fraction = item.partition(".")
        return seconds + ("." + fraction.ljust(6, "0") if fraction else ".000000")
    try:
        parsed = datetime.fromisoformat(item.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be a Slack epoch or ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone offset.")
    epoch = parsed.astimezone(timezone.utc).timestamp()
    return f"{epoch:.6f}"


def _iso_from_slack(value: str, field: str) -> str:
    try:
        parsed = datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError) as exc:
        raise ValueError(f"Slack returned an invalid {field} timestamp.") from exc
    return parsed.isoformat()


def _identifier(value: Any, field: str, *, limit: int = 256) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f"{field} must be a non-empty bounded string.")
    item = value.strip()
    if any(ord(character) < 32 or ord(character) == 127 for character in item):
        raise ValueError(f"{field} contains control characters.")
    return item


def _digest(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, allow_nan=False,
        sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _text_fields(value: Any, *, stored_limit: int, excerpt_limit: int) -> dict[str, Any]:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError("Slack message text must be text or null.")
    encoded = value.encode("utf-8")
    truncated = len(encoded) > stored_limit
    retained = encoded[:excerpt_limit] if truncated else encoded
    excerpt = retained.decode("utf-8", errors="ignore")
    return {
        "text_excerpt": excerpt,
        "text_sha256": hashlib.sha256(encoded).hexdigest(),
        "text_char_count": len(value),
        "text_byte_count": len(encoded),
        "text_truncated": truncated,
    }


def _checkpoint_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Slack checkpoint contains duplicate JSON keys.")
        result[key] = value
    return result


@dataclass(frozen=True)
class SlackConversationRef:
    """One exact conversation explicitly approved for read-only ingestion."""

    conversation_id: str
    conversation_type: str
    required_scopes: tuple[str, ...] = ("owner:private",)

    def __post_init__(self) -> None:
        channel_id = _identifier(self.conversation_id, "conversation_id", limit=32)
        if not _CHANNEL_ID_RE.fullmatch(channel_id):
            raise ValueError("conversation_id must be an exact Slack C, D, or G identifier.")
        if self.conversation_type not in _CHANNEL_TYPES:
            raise ValueError(f"conversation_type must be one of: {', '.join(sorted(_CHANNEL_TYPES))}.")
        expected_prefix = {
            "public_channel": "C", "private_channel": "G",
            "im": "D", "mpim": "G",
        }[self.conversation_type]
        if not channel_id.startswith(expected_prefix):
            raise ValueError("conversation ID prefix does not match conversation_type.")
        scopes = AccessContext(frozenset(self.required_scopes)).granted_scopes
        if not scopes:
            raise ValueError("conversation records must have explicit access scopes.")
        object.__setattr__(self, "conversation_id", channel_id)
        object.__setattr__(self, "required_scopes", tuple(sorted(scopes)))

    @property
    def provider_scope(self) -> str:
        return _HISTORY_SCOPE[self.conversation_type]


@dataclass(frozen=True)
class SlackThreadRef:
    """One explicitly selected Slack thread; threads are never expanded implicitly."""

    conversation_id: str
    message_ts: str
    conversation_type: str = "public_channel"
    required_scopes: tuple[str, ...] = ("owner:private",)

    def __post_init__(self) -> None:
        channel_id = _identifier(self.conversation_id, "conversation_id", limit=32)
        if not _CHANNEL_ID_RE.fullmatch(channel_id):
            raise ValueError("conversation_id must be an exact Slack C, D, or G identifier.")
        if self.conversation_type not in _CHANNEL_TYPES:
            raise ValueError(f"conversation_type must be one of: {', '.join(sorted(_CHANNEL_TYPES))}.")
        expected_prefix = {
            "public_channel": "C", "private_channel": "G",
            "im": "D", "mpim": "G",
        }[self.conversation_type]
        if not channel_id.startswith(expected_prefix):
            raise ValueError("conversation ID prefix does not match thread conversation_type.")
        timestamp = _slack_timestamp(self.message_ts, "message_ts")
        scopes = AccessContext(frozenset(self.required_scopes)).granted_scopes
        if not scopes:
            raise ValueError("thread records must have explicit access scopes.")
        object.__setattr__(self, "conversation_id", channel_id)
        object.__setattr__(self, "message_ts", timestamp)
        object.__setattr__(self, "required_scopes", tuple(sorted(scopes)))

    @property
    def provider_scope(self) -> str:
        return _HISTORY_SCOPE[self.conversation_type]


class UrllibSlackTransport:
    """Standard-library Slack Web API client using an explicitly supplied token."""

    def __init__(
        self,
        token: str | None = None,
        *,
        timeout_seconds: float = 20.0,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
    ) -> None:
        if token is not None and (not isinstance(token, str) or not token.strip()):
            raise ValueError("token must be None or a non-empty string.")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive number.")
        if isinstance(max_response_bytes, bool) or not isinstance(max_response_bytes, int) or max_response_bytes < 1024:
            raise ValueError("max_response_bytes must be an integer of at least 1024.")
        self._token = token.strip() if token else None
        self._timeout = float(timeout_seconds)
        self._max_response_bytes = max_response_bytes

    @property
    def token_type(self) -> str:
        """Classify the known Slack token prefixes without exposing the secret."""
        if self._token and self._token.startswith("xoxp-"):
            return "user"
        if self._token and self._token.startswith("xoxb-"):
            return "bot"
        return "unknown"

    @classmethod
    def from_environment(
        cls,
        env_var: str = "SLACK_TOKEN",
        *,
        timeout_seconds: float = 20.0,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
    ) -> "UrllibSlackTransport":
        """Explicit opt-in environment lookup. No token is read by the constructor."""
        if not isinstance(env_var, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", env_var):
            raise ValueError("env_var must be a valid environment variable name.")
        name = env_var
        token = os.environ.get(name)
        if not token:
            raise RuntimeError(f"Required Slack token environment variable {name!r} is not set.")
        return cls(token, timeout_seconds=timeout_seconds, max_response_bytes=max_response_bytes)

    def get(self, method: str, params: Mapping[str, str]) -> SlackPage:
        if not isinstance(method, str) or not re.fullmatch(r"[a-z.]{1,100}", method):
            raise ValueError("Slack Web API method name is invalid.")
        if not self._token:
            raise PermissionError("An explicit Slack API token is required for this read operation.")
        url = f"{SLACK_API_BASE}/{method}?{urlencode(dict(params))}"
        request = Request(
            url,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/json",
                "User-Agent": "NOVA-Knowledge-Intelligence/1.0",
            },
            method="GET",
        )
        try:
            with urlopen(request, timeout=self._timeout) as response:
                raw = response.read(self._max_response_bytes + 1)
                if len(raw) > self._max_response_bytes:
                    raise RuntimeError("Slack API response exceeded the configured byte limit.")
                headers = {key.lower(): value for key, value in response.headers.items()}
                status = getattr(response, "status", 200)
        except HTTPError as exc:
            headers = {key.lower(): value for key, value in (exc.headers.items() if exc.headers else [])}
            raise SlackAPIError(
                "http_error", status=exc.code, retry_after=headers.get("retry-after")
            ) from None
        except URLError as exc:
            raise RuntimeError(f"Slack transport failed ({type(exc.reason).__name__}).") from None

        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            raise RuntimeError("Slack API returned invalid JSON.") from None
        if not isinstance(payload, dict):
            raise RuntimeError("Slack API returned an unexpected response shape.")
        if payload.get("ok") is not True:
            error = payload.get("error")
            safe_error = error if isinstance(error, str) and re.fullmatch(r"[a-z0-9_]{1,100}", error) else "api_error"
            raise SlackAPIError(safe_error, status=status, retry_after=headers.get("retry-after"))
        return SlackPage(payload, headers)


class SlackSourceAdapter:
    """Bounded, read-only ingestion from explicitly allowlisted Slack conversations.

    No workspace discovery or full-history scan occurs. The caller supplies a
    lower time bound and exact conversation/thread IDs. Incomplete scans save
    per-resource cursors; an expired cursor restarts that bounded resource
    window and relies on idempotent records. The conservative default enforces
    at least 60 seconds between requests across CLI invocations and at most one
    API request per run. A zero interval is only for an app whose Tier 3 status
    has been independently verified. No automatic retries or sleeps occur.
    """

    source_platform = "slack"

    def __init__(
        self,
        conversations: Iterable[SlackConversationRef],
        *,
        oldest: str,
        transport: SlackTransport,
        granted_provider_scopes: Iterable[str],
        threads: Iterable[SlackThreadRef] = (),
        latest: str | None = None,
        max_requests_per_run: int = 1,
        minimum_request_interval_seconds: float = 60.0,
        page_size: int = DEFAULT_PAGE_SIZE,
        verified_tier3: bool = False,
        stored_text_limit: int = DEFAULT_TEXT_BYTES,
        excerpt_limit: int = DEFAULT_EXCERPT_BYTES,
        now_factory=None,
        workspace_id: str | None = None,
        retention_seconds: int | None = None,
    ) -> None:
        refs = tuple(conversations)
        thread_refs = tuple(threads)
        if not refs and not thread_refs:
            raise ValueError("at least one exact conversation or thread reference is required.")
        if len(refs) > MAX_CONVERSATIONS or len(thread_refs) > MAX_THREADS:
            raise ValueError("Slack adapter allowlist exceeds its resource limit.")
        if any(not isinstance(ref, SlackConversationRef) for ref in refs):
            raise TypeError("conversations must contain SlackConversationRef instances.")
        if any(not isinstance(ref, SlackThreadRef) for ref in thread_refs):
            raise TypeError("threads must contain SlackThreadRef instances.")
        conv_ids = [ref.conversation_id for ref in refs]
        if len(conv_ids) != len(set(conv_ids)):
            raise ValueError("conversation allowlist contains duplicate IDs.")
        thread_ids = [(ref.conversation_id, ref.message_ts) for ref in thread_refs]
        if len(thread_ids) != len(set(thread_ids)):
            raise ValueError("thread allowlist contains duplicate roots.")
        self.oldest = _slack_timestamp(oldest, "oldest")
        self.latest = _slack_timestamp(latest, "latest") if latest is not None else None
        if self.latest is not None and float(self.latest) <= float(self.oldest):
            raise ValueError("latest must be later than oldest.")
        if isinstance(max_requests_per_run, bool) or not isinstance(max_requests_per_run, int) or not 1 <= max_requests_per_run <= 100:
            raise ValueError("max_requests_per_run must be an integer between 1 and 100.")
        if not isinstance(verified_tier3, bool):
            raise ValueError("verified_tier3 must be a boolean.")
        if (
            isinstance(minimum_request_interval_seconds, bool)
            or not isinstance(minimum_request_interval_seconds, (int, float))
            or not 0 <= minimum_request_interval_seconds <= 3600
        ):
            raise ValueError("minimum_request_interval_seconds must be between 0 and 3600.")
        if not verified_tier3 and minimum_request_interval_seconds < 60:
            raise ValueError(
                "unverified Slack apps must enforce at least 60 seconds between requests; "
                "set verified_tier3 only after confirming internal or Marketplace Tier 3 status."
            )
        maximum_page_size = 999 if verified_tier3 else 15
        if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= maximum_page_size:
            raise ValueError(f"page_size must be between 1 and {maximum_page_size} for this Slack rate tier.")
        if retention_seconds is not None and (
            isinstance(retention_seconds, bool) or not isinstance(retention_seconds, int)
            or not 1 <= retention_seconds <= 315_360_000
        ):
            raise ValueError("retention_seconds must be between 1 second and 10 years.")
        if isinstance(stored_text_limit, bool) or not isinstance(stored_text_limit, int) or not 1 <= stored_text_limit <= MAX_TEXT_BYTES:
            raise ValueError(f"stored_text_limit must be between 1 and {MAX_TEXT_BYTES}.")
        if isinstance(excerpt_limit, bool) or not isinstance(excerpt_limit, int) or not 1 <= excerpt_limit <= stored_text_limit:
            raise ValueError("excerpt_limit must be between 1 and stored_text_limit.")
        if not hasattr(transport, "get"):
            raise TypeError("transport must implement get(method, params).")

        provider_scopes = AccessContext(frozenset(granted_provider_scopes)).granted_scopes
        if not provider_scopes:
            raise ValueError("granted_provider_scopes must contain at least one verified Slack scope.")
        required_provider_scopes = {ref.provider_scope for ref in refs}
        required_provider_scopes.update(ref.provider_scope for ref in thread_refs)
        missing = required_provider_scopes - provider_scopes
        if missing:
            raise PermissionError(
                "Slack connector configuration is missing required provider scope(s): "
                + ", ".join(sorted(missing))
            )

        self.conversations = tuple(sorted(refs, key=lambda item: item.conversation_id))
        self.threads = tuple(sorted(thread_refs, key=lambda item: (item.conversation_id, float(item.message_ts))))
        self.transport = transport
        self.granted_provider_scopes = provider_scopes
        self.max_requests_per_run = max_requests_per_run
        self.minimum_request_interval_seconds = float(minimum_request_interval_seconds)
        self.verified_tier3 = verified_tier3
        self._last_request_at: str | None = None
        self.page_size = page_size
        self.stored_text_limit = stored_text_limit
        self.excerpt_limit = excerpt_limit
        self.workspace_id = _identifier(workspace_id, "workspace_id", limit=64) if workspace_id else None
        self.retention_seconds = retention_seconds
        self.now_factory = now_factory or (lambda: datetime.now(timezone.utc))
        self.complete_scan = False
        self.checkpoint_after: str | None = None
        self._pending_relations: list[tuple[str, str, str, str]] = []
        self._pending_revisions: list[tuple[str, str, str, str]] = []
        self._scan_ingested_at: str | None = None
        self._resource_scopes: dict[str, tuple[str, ...]] = {}
        for ref in self.conversations:
            self._resource_scopes[ref.conversation_id] = ref.required_scopes
        for ref in self.threads:
            previous = self._resource_scopes.get(ref.conversation_id, ())
            self._resource_scopes[ref.conversation_id] = tuple(sorted(set(previous) | set(ref.required_scopes)))

        self._resource_fingerprint = _digest({
            "oldest": self.oldest,
            "latest": self.latest,
            "retention_seconds": self.retention_seconds,
            "conversations": [
                [ref.conversation_id, ref.conversation_type, list(ref.required_scopes)]
                for ref in self.conversations
            ],
            "threads": [
                [ref.conversation_id, ref.message_ts, list(ref.required_scopes)]
                for ref in self.threads
            ],
        })

    def _parse_checkpoint(
        self, checkpoint: str | None
    ) -> tuple[set[str], dict[str, str], str | None]:
        if checkpoint is None:
            return set(), {}, None
        if not isinstance(checkpoint, str):
            raise ValueError("Slack checkpoint must be None or a non-empty JSON string.")
        if len(checkpoint.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
            raise ValueError(f"Slack checkpoint exceeds the {MAX_CHECKPOINT_BYTES}-byte limit.")
        if not checkpoint.strip():
            raise ValueError("Slack checkpoint must be None or a non-empty JSON string.")
        try:
            payload = json.loads(checkpoint, object_pairs_hook=_checkpoint_pairs)
        except ValueError:
            raise
        except (json.JSONDecodeError, RecursionError):
            raise ValueError("Slack checkpoint is not valid JSON.") from None
        if not isinstance(payload, dict):
            raise ValueError("Slack checkpoint schema or allowlist does not match this adapter.")

        schema_version = payload.get("schema_version")
        if type(schema_version) is not int or schema_version not in {1, 2}:
            raise ValueError("Slack checkpoint schema or allowlist does not match this adapter.")
        expected_fields = (
            {"schema_version", "resource_fingerprint", "completed", "cursors"}
            if schema_version == 1
            else {"schema_version", "resource_fingerprint", "completed", "cursors", "last_request_at"}
        )
        if (
            set(payload) != expected_fields
            or payload.get("resource_fingerprint") != self._resource_fingerprint
            or not isinstance(payload.get("completed"), list)
            or not isinstance(payload.get("cursors"), dict)
        ):
            raise ValueError("Slack checkpoint schema or allowlist does not match this adapter.")

        last_request_at = payload.get("last_request_at") if schema_version == 2 else None
        if last_request_at is not None:
            if not isinstance(last_request_at, str) or not last_request_at.strip():
                raise ValueError("Slack checkpoint last_request_at is invalid.")
            try:
                parsed_last = datetime.fromisoformat(last_request_at.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("Slack checkpoint last_request_at is invalid.") from exc
            if parsed_last.tzinfo is None or parsed_last.utcoffset() is None:
                raise ValueError("Slack checkpoint last_request_at must include a timezone offset.")
            last_request_at = parsed_last.astimezone(timezone.utc).isoformat()

        allowed_streams = self._stream_keys()
        completed = payload["completed"]
        if (
            any(not isinstance(item, str) for item in completed)
            or len(completed) != len(set(completed))
            or any(item not in allowed_streams for item in completed)
        ):
            raise ValueError("Slack checkpoint contains an invalid completed stream.")
        cursors: dict[str, str] = {}
        for key, value in payload["cursors"].items():
            if key not in allowed_streams or key in completed:
                raise ValueError("Slack checkpoint contains an invalid cursor stream.")
            if (
                not isinstance(value, str) or not value or len(value.encode("utf-8")) > 4096
                or any(ord(character) < 32 or ord(character) == 127 for character in value)
            ):
                raise ValueError("Slack checkpoint contains an invalid cursor.")
            cursors[key] = value
        if set(completed) & set(cursors):
            raise ValueError("Slack checkpoint cannot mark a stream completed and resumable.")
        return set(completed), cursors, last_request_at

    def _checkpoint_json(
        self,
        completed: set[str],
        cursors: dict[str, str],
        last_request_at: str | None,
    ) -> str:
        value = json.dumps(
            {
                "schema_version": 2,
                "resource_fingerprint": self._resource_fingerprint,
                "completed": sorted(completed),
                "cursors": cursors,
                "last_request_at": last_request_at,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        if len(value.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
            raise ValueError("Slack checkpoint exceeds the configured byte limit.")
        return value

    def _cooldown_remaining(self, now: datetime) -> float:
        if self.minimum_request_interval_seconds <= 0 or self._last_request_at is None:
            return 0.0
        previous = datetime.fromisoformat(self._last_request_at)
        elapsed = (now - previous).total_seconds()
        if elapsed < 0:
            raise RuntimeError("Local clock moved behind the last Slack request; refusing to bypass the rate-limit guard.")
        return max(0.0, self.minimum_request_interval_seconds - elapsed)

    def _stream_keys(self) -> tuple[str, ...]:
        history = [f"history:{ref.conversation_id}" for ref in self.conversations]
        threads = [f"thread:{ref.conversation_id}:{ref.message_ts}" for ref in self.threads]
        return tuple(history + threads)

    def _params(self, resource: SlackConversationRef | SlackThreadRef, cursor: str | None) -> dict[str, str]:
        params = {
            "channel": resource.conversation_id,
            "oldest": self.oldest,
            "limit": str(self.page_size),
            "inclusive": "true",
        }
        if self.latest is not None:
            params["latest"] = self.latest
        if cursor:
            params["cursor"] = cursor
        if isinstance(resource, SlackThreadRef):
            params["ts"] = resource.message_ts
        return params

    def _record(self, channel_id: str, message: Mapping[str, Any]) -> KnowledgeRecord:
        ts = _slack_timestamp(message.get("ts"), "message ts")
        user_id = message.get("user")
        if user_id is not None:
            user_id = _identifier(user_id, "message user", limit=64)
        thread_ts = message.get("thread_ts")
        if thread_ts is not None:
            thread_ts = _slack_timestamp(thread_ts, "thread_ts")
        text_fields = _text_fields(
            message.get("text"),
            stored_limit=self.stored_text_limit,
            excerpt_limit=self.excerpt_limit,
        )
        edited = message.get("edited")
        edited_at = None
        if isinstance(edited, dict) and isinstance(edited.get("ts"), str):
            edited_at = _slack_timestamp(edited["ts"], "edited.ts")
        files = message.get("files")
        file_refs: list[str] = []
        if isinstance(files, list):
            for item in files[:32]:
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    file_refs.append(item["id"][:64])
        payload_snapshot = {
            "text_sha256": text_fields["text_sha256"],
            "text_excerpt": text_fields["text_excerpt"],
            "subtype": message.get("subtype") if isinstance(message.get("subtype"), str) else None,
            "thread_ts": thread_ts,
            "edited_at": edited_at,
            "files": sorted(set(file_refs)),
            "author_id": user_id,
        }
        revision_digest = _digest(payload_snapshot)
        revision = f"{edited_at or ts}#{revision_digest[:20]}"
        source_id = f"message:{channel_id}:{ts}"
        record_id = f"slack:{channel_id}:{ts}:rev:{revision}"
        source_uri = f"https://app.slack.com/archives/{channel_id}/p{ts.replace('.', '')}"
        is_reply = thread_ts is not None and thread_ts != ts
        required_scopes = self._resource_scopes.get(channel_id, ("owner:private",))
        ingested_at = self._scan_ingested_at or _iso_from_slack(self._now(), "ingestion")
        expires_at = None
        if self.retention_seconds is not None:
            base_time = datetime.fromisoformat(ingested_at.replace("Z", "+00:00"))
            expires_at = (base_time + timedelta(seconds=self.retention_seconds)).isoformat()
        record = KnowledgeRecord(
            record_id=record_id,
            kind="contribution" if is_reply else "conversation",
            status="observed",
            source_platform=self.source_platform,
            source_id=source_id,
            source_uri=source_uri,
            source_revision=revision,
            observed_at=_iso_from_slack(ts, "message"),
            ingested_at=ingested_at,
            expires_at=expires_at,
            actor_ref=f"slack:user:{user_id}" if user_id else None,
            domains=("community-discussion",),
            concepts=("slack-message", "thread-reply" if is_reply else "thread-root"),
            required_scopes=required_scopes,
            payload={
                "conversation_id": channel_id,
                "message_ts": ts,
                "thread_ts": thread_ts,
                "reply_count": message.get("reply_count") if isinstance(message.get("reply_count"), int) else 0,
                "subtype": payload_snapshot["subtype"],
                "author_id": user_id,
                "edited_at": edited_at,
                "files": payload_snapshot["files"],
                **{key: value for key, value in text_fields.items() if key != "text_char_count"},
                "source_content_sha256": revision_digest,
            },
            evidence_refs=(source_uri,),
        )
        if is_reply and thread_ts:
            self._pending_relations.append(
                (record.record_id, f"message:{channel_id}:{thread_ts}", source_uri, _iso_from_slack(ts, "message"))
            )
        self._pending_revisions.append(
            (record.record_id, source_id, source_uri, _iso_from_slack(ts, "message"))
        )
        return record

    def _now(self) -> datetime:
        value = self.now_factory()
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("now_factory must return a timezone-aware datetime.")
        return value.astimezone(timezone.utc)

    def _process_page(self, channel_id: str, page: SlackPage) -> Iterable[KnowledgeRecord]:
        messages = page.data.get("messages")
        if not isinstance(messages, list):
            raise RuntimeError("Slack returned an unexpected messages response shape.")
        for message in messages:
            if not isinstance(message, dict):
                raise RuntimeError("Slack returned an invalid message object.")
            yield_record = self._record(channel_id, message)
            yield yield_record

    def iter_records(self, checkpoint: str | None = None) -> Iterable[KnowledgeRecord]:
        completed, cursors, last_request_at = self._parse_checkpoint(checkpoint)
        scan_started = self._now()
        self._scan_ingested_at = scan_started.isoformat()
        self._pending_relations = []
        self._pending_revisions = []
        self._last_request_at = last_request_at
        requests_used = 0
        next_completed = set(completed)
        next_cursors = dict(cursors)
        all_streams = []
        for ref in self.conversations:
            all_streams.append((f"history:{ref.conversation_id}", "conversations.history", ref))
        for ref in self.threads:
            all_streams.append((f"thread:{ref.conversation_id}:{ref.message_ts}", "conversations.replies", ref))

        self.complete_scan = False
        self.checkpoint_after = self._checkpoint_json(
            next_completed, next_cursors, self._last_request_at
        )
        for stream_key, method, resource in all_streams:
            if stream_key in next_completed:
                continue
            cursor = next_cursors.get(stream_key)
            if requests_used >= self.max_requests_per_run:
                break

            restarted_invalid_cursor = False
            while requests_used < self.max_requests_per_run:
                request_started = self._now()
                remaining = self._cooldown_remaining(request_started)
                if remaining > 0:
                    if requests_used == 0:
                        raise RuntimeError(
                            "Slack request cooldown is active; retry after approximately "
                            f"{int(remaining + 0.999)} seconds."
                        )
                    break

                params = self._params(resource, cursor)
                requests_used += 1
                self._last_request_at = request_started.isoformat()
                # Persist the request timestamp before making the network call.
                # The CLI saves this checkpoint even on a transport/rate-limit
                # exception, preventing immediate retry loops across invocations.
                self.checkpoint_after = self._checkpoint_json(
                    next_completed, next_cursors, self._last_request_at
                )
                try:
                    page = self.transport.get(method, params)
                except SlackAPIError as exc:
                    if exc.error == "invalid_cursor" and cursor and not restarted_invalid_cursor:
                        cursor = None
                        next_cursors.pop(stream_key, None)
                        restarted_invalid_cursor = True
                        self.checkpoint_after = self._checkpoint_json(
                            next_completed, next_cursors, self._last_request_at
                        )
                        if self.minimum_request_interval_seconds > 0:
                            break
                        continue
                    raise

                for record in self._process_page(resource.conversation_id, page):
                    yield record

                metadata = page.data.get("response_metadata")
                next_cursor = metadata.get("next_cursor") if isinstance(metadata, dict) else None
                if isinstance(next_cursor, str) and next_cursor:
                    next_cursors[stream_key] = next_cursor
                    cursor = next_cursor
                    self.checkpoint_after = self._checkpoint_json(
                        next_completed, next_cursors, self._last_request_at
                    )
                    if (
                        requests_used >= self.max_requests_per_run
                        or self.minimum_request_interval_seconds > 0
                    ):
                        break
                    continue

                next_cursors.pop(stream_key, None)
                next_completed.add(stream_key)
                self.checkpoint_after = self._checkpoint_json(
                    next_completed, next_cursors, self._last_request_at
                )
                break

            if stream_key not in next_completed:
                break

        self.complete_scan = all(
            stream_key in next_completed for stream_key, _, _ in all_streams
        )
        self.checkpoint_after = self._checkpoint_json(
            next_completed, next_cursors, self._last_request_at
        )

    def iter_relations(self, store) -> Iterable[KnowledgeRelation]:
        access = AccessContext(frozenset(
            scope for scopes in self._resource_scopes.values() for scope in scopes
        ))
        for source_record_id, stable_source_id, source_uri, observed_at in self._pending_revisions:
            previous = store.find_latest_source_record(
                self.source_platform, stable_source_id, access,
                exclude_record_id=source_record_id,
            )
            if previous is not None:
                yield KnowledgeRelation(
                    source_id=source_record_id,
                    predicate="supersedes",
                    target_id=previous.record_id,
                    source_uri=source_uri,
                    created_at=observed_at,
                )
        for source_record_id, parent_source_id, source_uri, created_at in self._pending_relations:
            parent = store.find_latest_source_record(
                self.source_platform, parent_source_id, access
            )
            if parent is not None:
                yield KnowledgeRelation(
                    source_id=source_record_id,
                    predicate="discussed_in",
                    target_id=parent.record_id,
                    source_uri=source_uri,
                    created_at=created_at,
                )


__all__ = [
    "SlackAPIError",
    "SlackConversationRef",
    "SlackPage",
    "SlackSourceAdapter",
    "SlackThreadRef",
    "SlackTransport",
    "UrllibSlackTransport",
]
