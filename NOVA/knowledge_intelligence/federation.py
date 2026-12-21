"""Entity federation, representation, and explicit graduated-access policy.

Relationships describe institutional/collective context. They do not, by
themselves, grant access. Access is granted explicitly, directionally, and
for named scopes; grants do not propagate transitively.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Iterable

from .records import AccessContext

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/+-]{0,159}$")


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string.")
    item = value.strip()
    if not _ID_RE.fullmatch(item):
        raise ValueError(f"{field} is not a valid non-empty identifier.")
    return item


def _time(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp.")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone offset.")
    return parsed.astimezone(timezone.utc).isoformat()


def _current_time(value: datetime | str | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, str):
        normalized = _time(value, "now")
        assert normalized is not None
        return datetime.fromisoformat(normalized)
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime or ISO-8601 string.")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class EntityRepresentation:
    """A principal's explicitly assigned representation of one entity.

    A person may hold several representations, but a request selects one
    acting_entity_id. Scopes from another representation are never merged
    implicitly into the selected entity's context.
    """

    principal_id: str
    entity_id: str
    role_id: str
    granted_scopes: tuple[str, ...] = ()
    active: bool = True

    def __post_init__(self) -> None:
        for field in ("principal_id", "entity_id", "role_id"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        scopes = AccessContext(frozenset(self.granted_scopes)).granted_scopes
        object.__setattr__(self, "granted_scopes", tuple(sorted(scopes)))
        if not isinstance(self.active, bool):
            raise ValueError("active must be a boolean.")


@dataclass(frozen=True)
class EntityRelationship:
    """A directed institutional or collaborative relationship.

    The relationship alone conveys no permissions. A separate access grant
    must refer to this relationship and name its direction and scopes.
    """

    relationship_id: str
    source_entity_id: str
    target_entity_id: str
    relationship_type: str
    active: bool = True

    def __post_init__(self) -> None:
        for field in ("relationship_id", "source_entity_id", "target_entity_id", "relationship_type"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        if self.source_entity_id == self.target_entity_id:
            raise ValueError("an entity relationship must connect different entities.")
        if not isinstance(self.active, bool):
            raise ValueError("active must be a boolean.")


@dataclass(frozen=True)
class EntityAccessGrant:
    """Explicit directional permission attached to one active relationship."""

    grant_id: str
    relationship_id: str
    grantor_entity_id: str
    grantee_entity_id: str
    scopes: tuple[str, ...]
    valid_from: str | None = None
    expires_at: str | None = None
    active: bool = True

    def __post_init__(self) -> None:
        for field in ("grant_id", "relationship_id", "grantor_entity_id", "grantee_entity_id"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        scopes = AccessContext(frozenset(self.scopes)).granted_scopes
        if not scopes:
            raise ValueError("an access grant must contain at least one explicit scope.")
        object.__setattr__(self, "scopes", tuple(sorted(scopes)))
        start = _time(self.valid_from, "valid_from")
        end = _time(self.expires_at, "expires_at")
        object.__setattr__(self, "valid_from", start)
        object.__setattr__(self, "expires_at", end)
        if start and end and datetime.fromisoformat(end) <= datetime.fromisoformat(start):
            raise ValueError("expires_at must be later than valid_from.")
        if not isinstance(self.active, bool):
            raise ValueError("active must be a boolean.")


def build_federated_access_context(
    principal_id: str,
    acting_entity_id: str,
    representations: Iterable[EntityRepresentation],
    relationships: Iterable[EntityRelationship],
    grants: Iterable[EntityAccessGrant],
    *,
    now: datetime | str | None = None,
) -> AccessContext:
    """Build one entity-specific AccessContext from explicit assignments/grants.

    Only scopes on the selected active representation and grants explicitly
    addressed to that acting entity are included. Grants must reference an
    active relationship in the same direction. No recursive or transitive
    relationship traversal is performed.
    """
    principal = _identifier(principal_id, "principal_id")
    acting = _identifier(acting_entity_id, "acting_entity_id")
    instant = _current_time(now)

    matching_representations = [
        item for item in representations
        if item.principal_id == principal and item.entity_id == acting and item.active
    ]
    if not matching_representations:
        raise PermissionError("principal has no active representation of the acting entity.")

    scopes: set[str] = set()
    for representation in matching_representations:
        scopes.update(representation.granted_scopes)

    relationship_map: dict[str, EntityRelationship] = {}
    for relationship in relationships:
        if relationship.relationship_id in relationship_map:
            raise ValueError("duplicate relationship_id.")
        relationship_map[relationship.relationship_id] = relationship

    for grant in grants:
        relationship = relationship_map.get(grant.relationship_id)
        if relationship is None:
            raise ValueError("access grant references an unknown relationship.")
        if (
            grant.grantor_entity_id != relationship.source_entity_id
            or grant.grantee_entity_id != relationship.target_entity_id
        ):
            raise ValueError("access grant direction does not match its relationship.")
        if not relationship.active or not grant.active or grant.grantee_entity_id != acting:
            continue
        if grant.valid_from and instant < datetime.fromisoformat(grant.valid_from):
            continue
        if grant.expires_at and instant >= datetime.fromisoformat(grant.expires_at):
            continue
        scopes.update(grant.scopes)

    return AccessContext(frozenset(scopes))


__all__ = [
    "EntityAccessGrant",
    "EntityRelationship",
    "EntityRepresentation",
    "build_federated_access_context",
]
