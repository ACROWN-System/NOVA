"""Portable, field-scoped profiles and verified external-account link records.

Profiles describe either a human principal or an entity. A profile field is
visible only when its own scopes are granted. Linking an external account
identifies a subject; it does not grant message, file, or workspace access.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
from typing import Any, Iterable

from .records import AccessContext

_PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/+-]{0,159}$")
_FIELD_ID_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,79}$")
_PROFILE_TYPES = frozenset({
    "personal", "institutional", "developer", "creator", "community",
    "organisation", "project", "service", "research",
})
_SUBJECT_TYPES = frozenset({
    "human", "si", "integrated_entity", "collective", "organisation",
    "community", "project", "service",
})
_PROOF_METHODS = frozenset({
    "oauth_authorization", "signed_challenge", "provider_verified",
})
MAX_PROFILE_FIELD_BYTES = 8192


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not _PROFILE_ID_RE.fullmatch(value.strip()):
        raise ValueError(f"{field} must be a valid non-empty identifier.")
    return value.strip()


def _timestamp(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp.")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone offset.")
    return parsed.astimezone(timezone.utc).isoformat()


def _canonical_json(value: Any) -> str:
    try:
        encoded = json.dumps(
            value, ensure_ascii=False, allow_nan=False,
            sort_keys=True, separators=(",", ":"),
        )
        if len(encoded.encode("utf-8")) > MAX_PROFILE_FIELD_BYTES:
            raise ValueError("profile field exceeds the 8192-byte limit.")
        json.loads(encoded)
        return encoded
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("profile field must be finite, bounded JSON data.") from exc


@dataclass(frozen=True)
class ProfileField:
    """One independently permissioned profile value stored as canonical JSON."""

    field_id: str
    value_json: str
    required_scopes: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.field_id, str) or not _FIELD_ID_RE.fullmatch(self.field_id.strip()):
            raise ValueError("field_id must be a lower-case profile field identifier.")
        object.__setattr__(self, "field_id", self.field_id.strip())
        if not isinstance(self.value_json, str):
            raise ValueError("value_json must be a JSON string.")
        try:
            decoded = json.loads(
                self.value_json,
                parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
            )
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("value_json must contain valid finite JSON.") from exc
        object.__setattr__(self, "value_json", _canonical_json(decoded))
        scopes = AccessContext(frozenset(self.required_scopes)).granted_scopes
        if not scopes:
            raise ValueError("profile fields must have explicit visibility scopes.")
        object.__setattr__(self, "required_scopes", tuple(sorted(scopes)))

    @classmethod
    def from_value(
        cls, field_id: str, value: Any, required_scopes: Iterable[str]
    ) -> "ProfileField":
        return cls(field_id, _canonical_json(value), tuple(required_scopes))

    @property
    def value(self) -> Any:
        """Return a detached JSON value; callers cannot mutate stored profile state."""
        return json.loads(self.value_json)


@dataclass(frozen=True)
class SubjectProfile:
    """Optional profile for one human or entity, not a mandatory global template."""

    profile_id: str
    subject_id: str
    subject_type: str
    profile_type: str
    fields: tuple[ProfileField, ...]

    def __post_init__(self) -> None:
        for field in ("profile_id", "subject_id"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        if self.subject_type not in _SUBJECT_TYPES:
            raise ValueError(f"subject_type must be one of: {', '.join(sorted(_SUBJECT_TYPES))}.")
        if self.profile_type not in _PROFILE_TYPES:
            raise ValueError(f"profile_type must be one of: {', '.join(sorted(_PROFILE_TYPES))}.")
        fields = tuple(self.fields)
        if any(not isinstance(item, ProfileField) for item in fields):
            raise TypeError("profile fields must be ProfileField instances.")
        object.__setattr__(self, "fields", fields)
        names = [item.field_id for item in fields]
        if len(names) != len(set(names)):
            raise ValueError("profile field identifiers must be unique.")

    def visible_fields(self, access: AccessContext) -> dict[str, Any]:
        """Return only fields whose individual scopes are all granted."""
        if not isinstance(access, AccessContext):
            raise TypeError("access must be an AccessContext.")
        available = []
        granted = access.granted_scopes
        for item in self.fields:
            if set(item.required_scopes).issubset(granted):
                available.append((item.field_id, item.value))
        return dict(available)


@dataclass(frozen=True)
class ExternalAccountLink:
    """Verified identity association; connector permissions remain separate.

    proof_reference is an opaque audit reference, not a token or proof secret.
    consent_scopes record the purpose the subject approved for identity linking;
    they are not provider OAuth scopes or NOVA connector capabilities.
    """

    subject_id: str
    platform_id: str
    account_ref: str
    proof_method: str
    proof_reference: str
    verified_at: str
    consent_scopes: tuple[str, ...]
    active: bool = True
    revoked_at: str | None = None

    def __post_init__(self) -> None:
        for field in ("subject_id", "account_ref", "proof_reference"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        if not isinstance(self.platform_id, str) or not re.fullmatch(
            r"[a-z][a-z0-9-]{0,63}", self.platform_id.strip()
        ):
            raise ValueError("platform_id must be a lower-case platform identifier.")
        object.__setattr__(self, "platform_id", self.platform_id.strip())
        if self.proof_method not in _PROOF_METHODS:
            raise ValueError(f"proof_method must be one of: {', '.join(sorted(_PROOF_METHODS))}.")
        verified = _timestamp(self.verified_at, "verified_at")
        object.__setattr__(self, "verified_at", verified)
        scopes = AccessContext(frozenset(self.consent_scopes)).granted_scopes
        if not scopes:
            raise ValueError("account-link consent must name at least one purpose scope.")
        object.__setattr__(self, "consent_scopes", tuple(sorted(scopes)))
        if not isinstance(self.active, bool):
            raise ValueError("active must be a boolean.")
        if self.revoked_at is not None:
            revoked = _timestamp(self.revoked_at, "revoked_at")
            if datetime.fromisoformat(revoked) < datetime.fromisoformat(verified):
                raise ValueError("revoked_at cannot be earlier than verified_at.")
            object.__setattr__(self, "revoked_at", revoked)
            if self.active:
                raise ValueError("a revoked account link cannot remain active.")

    @property
    def is_active(self) -> bool:
        return self.active and self.revoked_at is None


__all__ = ["ExternalAccountLink", "ProfileField", "SubjectProfile"]
