"""Source-neutral, provenance-preserving records for NOVA knowledge retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from types import MappingProxyType
from typing import Any, Mapping


KINDS = frozenset(
    {
        "assertion", "concept", "decision", "discovery", "evidence", "issue",
        "method", "question", "risk", "action", "entity", "conversation",
        "contribution", "person", "community", "project", "observation",
        "opportunity", "pattern",
    }
)
STATUSES = frozenset(
    {
        "observed", "attributed_claim", "independently_verified", "hypothesis",
        "opinion", "proposal", "decision", "rejected", "superseded", "historical",
    }
)
RELATIONS = frozenset(
    {
        "supports", "contradicts", "supersedes", "derived_from",
        "shares_mechanism_with", "potentially_transfers_to", "requires",
        "blocks", "authored_by", "discussed_in", "tests", "implements",
        "depends_on", "relates_to", "originated_in", "contributed_to",
        "participated_in", "observed_in", "has_contribution", "superseded_by",
    }
)

_TAG_RE = re.compile(r"^[\w][\w.:/@+-]{0,127}$", re.UNICODE)
MAX_PAYLOAD_BYTES = 16_384
MAX_TAGS_PER_FIELD = 64
MAX_EVIDENCE_REFS = 128


def _text(value: Any, field: str, *, optional: bool = False) -> str | None:
    if optional and value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string.")
    if "\x00" in value:
        raise ValueError(f"{field} must not contain NUL characters.")
    return value.strip()


def _tags(values: Any, field: str, *, default: tuple[str, ...] = ()) -> tuple[str, ...]:
    if values is None:
        values = default
    if not isinstance(values, (list, tuple, set, frozenset)):
        raise ValueError(f"{field} must be a collection of strings.")
    if len(values) > MAX_TAGS_PER_FIELD:
        raise ValueError(f"{field} exceeds the {MAX_TAGS_PER_FIELD}-tag limit.")
    result: list[str] = []
    for value in values:
        item = _text(value, field)
        assert item is not None
        if not _TAG_RE.fullmatch(item):
            raise ValueError(f"{field} contains an invalid tag: {item!r}.")
        if item not in result:
            result.append(item)
    return tuple(sorted(result))


def _references(values: Any, field: str) -> tuple[str, ...]:
    if values is None:
        values = ()
    if not isinstance(values, (list, tuple, set, frozenset)):
        raise ValueError(f"{field} must be a collection of references.")
    if len(values) > MAX_EVIDENCE_REFS:
        raise ValueError(f"{field} exceeds the {MAX_EVIDENCE_REFS}-reference limit.")
    result: list[str] = []
    for value in values:
        item = _text(value, field)
        assert item is not None
        if len(item.encode("utf-8")) > 4096:
            raise ValueError(f"{field} references exceed the 4096-byte limit.")
        if "\n" in item or "\r" in item:
            raise ValueError(f"{field} references must not contain line breaks.")
        if item not in result:
            result.append(item)
    return tuple(sorted(result))


def _timestamp(value: Any, field: str, *, optional: bool = False) -> str | None:
    item = _text(value, field, optional=optional)
    if item is None:
        return None
    try:
        parsed = datetime.fromisoformat(item.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone offset.")
    return parsed.astimezone(timezone.utc).isoformat()


def _freeze_json(value: Any) -> Any:
    """Recursively freeze already-validated JSON so record identity cannot drift."""
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze_json(child) for key, child in value.items()})
    if isinstance(value, list):
        return tuple(_freeze_json(child) for child in value)
    return value


def _thaw_json(value: Any) -> Any:
    """Return an independent ordinary JSON structure for serialization/callers."""
    if isinstance(value, Mapping):
        return {key: _thaw_json(child) for key, child in value.items()}
    if isinstance(value, tuple):
        return [_thaw_json(child) for child in value]
    return value


def _json_object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object.")
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)
        if len(encoded.encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise ValueError(f"{field} exceeds the {MAX_PAYLOAD_BYTES}-byte compact-record limit.")
        decoded = json.loads(encoded)
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError(f"{field} must contain only finite JSON values within the compact-record limit.") from exc
    if not isinstance(decoded, dict):
        raise ValueError(f"{field} must be an object.")
    return decoded


@dataclass(frozen=True)
class KnowledgeRecord:
    """Compact knowledge unit; original source material remains at source_uri.

    payload contains the smallest task-useful representation. It is not a
    replacement for the source conversation or document. required_scopes
    defaults to owner-private so a record is never accidentally public.
    """

    record_id: str
    kind: str
    status: str
    source_platform: str
    source_id: str
    source_uri: str
    ingested_at: str
    payload: Mapping[str, Any]
    observed_at: str | None = None
    source_revision: str | None = None
    actor_ref: str | None = None
    domains: tuple[str, ...] = ()
    projects: tuple[str, ...] = ()
    concepts: tuple[str, ...] = ()
    required_scopes: tuple[str, ...] = ("owner:private",)
    evidence_refs: tuple[str, ...] = ()
    expires_at: str | None = None

    def __post_init__(self) -> None:
        limits = {
            "record_id": 512,
            "kind": 64,
            "status": 64,
            "source_platform": 100,
            "source_id": 512,
            "source_uri": 4096,
        }
        for field, max_bytes in limits.items():
            normalized = _text(getattr(self, field), field)
            assert normalized is not None
            if len(normalized.encode("utf-8")) > max_bytes:
                raise ValueError(f"{field} exceeds the {max_bytes}-byte limit.")
            object.__setattr__(self, field, normalized)

        if self.kind not in KINDS:
            raise ValueError(f"kind must be one of: {', '.join(sorted(KINDS))}.")
        if self.status not in STATUSES:
            raise ValueError(f"status must be one of: {', '.join(sorted(STATUSES))}.")

        normalized_ingested_at = _timestamp(self.ingested_at, "ingested_at")
        assert normalized_ingested_at is not None
        object.__setattr__(self, "ingested_at", normalized_ingested_at)
        normalized_observed_at = _timestamp(self.observed_at, "observed_at", optional=True)
        object.__setattr__(self, "observed_at", normalized_observed_at)
        normalized_expires_at = _timestamp(self.expires_at, "expires_at", optional=True)
        object.__setattr__(self, "expires_at", normalized_expires_at)

        for field, max_bytes in (("source_revision", 1024), ("actor_ref", 512)):
            normalized = _text(getattr(self, field), field, optional=True)
            if normalized is not None and len(normalized.encode("utf-8")) > max_bytes:
                raise ValueError(f"{field} exceeds the {max_bytes}-byte limit.")
            object.__setattr__(self, field, normalized)
        normalized_payload = _json_object(self.payload, "payload")
        if not normalized_payload:
            raise ValueError("payload must not be empty.")
        object.__setattr__(self, "domains", _tags(self.domains, "domains"))
        object.__setattr__(self, "projects", _tags(self.projects, "projects"))
        object.__setattr__(self, "concepts", _tags(self.concepts, "concepts"))
        scopes = _tags(self.required_scopes, "required_scopes", default=("owner:private",))
        if not scopes:
            raise ValueError("required_scopes must not be empty; use an explicit public scope when intended.")
        object.__setattr__(self, "required_scopes", scopes)
        object.__setattr__(self, "evidence_refs", _references(self.evidence_refs, "evidence_refs"))
        object.__setattr__(self, "payload", _freeze_json(normalized_payload))

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "kind": self.kind,
            "status": self.status,
            "source_platform": self.source_platform,
            "source_id": self.source_id,
            "source_uri": self.source_uri,
            "source_revision": self.source_revision,
            "observed_at": self.observed_at,
            "ingested_at": self.ingested_at,
            "actor_ref": self.actor_ref,
            "domains": list(self.domains),
            "projects": list(self.projects),
            "concepts": list(self.concepts),
            "required_scopes": list(self.required_scopes),
            "payload": _thaw_json(self.payload),
            "evidence_refs": list(self.evidence_refs),
            "expires_at": self.expires_at,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "KnowledgeRecord":
        if not isinstance(value, Mapping):
            raise ValueError("record must be an object.")
        allowed = {
            "record_id", "kind", "status", "source_platform", "source_id", "source_uri",
            "source_revision", "observed_at", "ingested_at", "actor_ref", "domains",
            "projects", "concepts", "required_scopes", "payload", "evidence_refs", "expires_at",
        }
        unknown = set(value) - allowed
        if unknown:
            raise ValueError(f"record contains unknown fields: {', '.join(sorted(unknown))}.")
        return cls(**dict(value))

    @property
    def fingerprint(self) -> str:
        """Fingerprint source knowledge, not the time this copy was ingested."""
        canonical_record = self.to_dict()
        canonical_record.pop("ingested_at")
        canonical_record.pop("expires_at")
        canonical = json.dumps(
            canonical_record, ensure_ascii=False, allow_nan=False,
            sort_keys=True, separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @property
    def index_text(self) -> str:
        """Machine-retrieval text; never includes the original raw conversation."""
        values: list[str] = [self.kind, self.status, *self.domains, *self.projects, *self.concepts]

        def visit(value: Any) -> None:
            if isinstance(value, str):
                values.append(value)
            elif isinstance(value, Mapping):
                for key in sorted(value):
                    values.append(str(key))
                    visit(value[key])
            elif isinstance(value, (list, tuple)):
                for child in value:
                    visit(child)

        visit(self.payload)
        return " ".join(values)


@dataclass(frozen=True)
class AccessContext:
    """Explicit capabilities required to read records and their relationships."""

    granted_scopes: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "granted_scopes",
            frozenset(_tags(self.granted_scopes, "granted_scopes")),
        )

    def can_read(self, record: KnowledgeRecord) -> bool:
        return set(record.required_scopes).issubset(self.granted_scopes)
