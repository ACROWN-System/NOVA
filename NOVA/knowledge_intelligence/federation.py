"""Entity federation, bounded delegation, and explicit graduated-access policy.

Relationships describe institutional/collective context and never grant access
by themselves. Direct grants may explicitly permit bounded delegation. Every
delegated hop must narrow scope, preserve validity constraints, and be issued
by an active principal with authority to delegate the specific scopes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Iterable

from .records import AccessContext

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/+-]{0,159}$")
MAX_DELEGATION_DEPTH = 16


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


def _scopes(values: Iterable[str], field: str) -> tuple[str, ...]:
    return tuple(sorted(AccessContext(frozenset(values)).granted_scopes))


@dataclass(frozen=True)
class EntityRepresentation:
    """A principal's explicit representation and scoped authority for one entity.

    granted_scopes authorize the principal to act within the entity.
    delegable_scopes are a separate, narrower set the principal may delegate
    onward when an applicable parent grant also allows that delegation.
    """

    principal_id: str
    entity_id: str
    role_id: str
    granted_scopes: tuple[str, ...] = ()
    active: bool = True
    delegable_scopes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for field in ("principal_id", "entity_id", "role_id"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        scopes = _scopes(self.granted_scopes, "granted_scopes")
        delegable = _scopes(self.delegable_scopes, "delegable_scopes")
        if not set(delegable).issubset(scopes):
            raise ValueError("delegable_scopes must be a subset of granted_scopes.")
        object.__setattr__(self, "granted_scopes", scopes)
        object.__setattr__(self, "delegable_scopes", delegable)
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
    """One explicit grant, optionally derived from a parent grant.

    max_delegation_depth is the maximum number of further hops this grant
    permits. It must decrease at every hop. delegable_scopes is a subset of
    this grant's scopes; a child can receive only scopes in that subset.
    """

    grant_id: str
    relationship_id: str
    grantor_entity_id: str
    grantee_entity_id: str
    scopes: tuple[str, ...]
    valid_from: str | None = None
    expires_at: str | None = None
    active: bool = True
    parent_grant_id: str | None = None
    issuer_principal_id: str | None = None
    delegable_scopes: tuple[str, ...] = ()
    max_delegation_depth: int = 0
    status_observed_at: str | None = None

    def __post_init__(self) -> None:
        for field in ("grant_id", "relationship_id", "grantor_entity_id", "grantee_entity_id"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        if self.parent_grant_id is not None:
            object.__setattr__(self, "parent_grant_id", _identifier(self.parent_grant_id, "parent_grant_id"))
        if self.issuer_principal_id is not None:
            object.__setattr__(self, "issuer_principal_id", _identifier(self.issuer_principal_id, "issuer_principal_id"))
        if self.parent_grant_id is not None and self.issuer_principal_id is None:
            raise ValueError("a delegated grant must identify the principal who issued that hop.")
        scopes = _scopes(self.scopes, "scopes")
        if not scopes:
            raise ValueError("an access grant must contain at least one explicit scope.")
        delegable = _scopes(self.delegable_scopes, "delegable_scopes")
        if not set(delegable).issubset(scopes):
            raise ValueError("delegable_scopes must be a subset of grant scopes.")
        if type(self.max_delegation_depth) is not int or not 0 <= self.max_delegation_depth <= MAX_DELEGATION_DEPTH:
            raise ValueError(f"max_delegation_depth must be between 0 and {MAX_DELEGATION_DEPTH}.")
        if bool(delegable) != (self.max_delegation_depth > 0):
            raise ValueError("delegable_scopes and max_delegation_depth must either both be set or both be empty.")
        object.__setattr__(self, "scopes", scopes)
        object.__setattr__(self, "delegable_scopes", delegable)
        start = _time(self.valid_from, "valid_from")
        end = _time(self.expires_at, "expires_at")
        observed = _time(self.status_observed_at, "status_observed_at")
        object.__setattr__(self, "valid_from", start)
        object.__setattr__(self, "expires_at", end)
        object.__setattr__(self, "status_observed_at", observed)
        if start and end and datetime.fromisoformat(end) <= datetime.fromisoformat(start):
            raise ValueError("expires_at must be later than valid_from.")
        if not isinstance(self.active, bool):
            raise ValueError("active must be a boolean.")


def _grant_is_effective(
    grant: EntityAccessGrant,
    grants: dict[str, EntityAccessGrant],
    relationships: dict[str, EntityRelationship],
    representations: tuple[EntityRepresentation, ...],
    instant: datetime,
    *,
    max_status_age_seconds: int | None,
    visiting: set[str] | None = None,
) -> bool:
    """Validate the complete ancestor chain and the issuer authority at each hop."""
    if visiting is None:
        visiting = set()
    if grant.grant_id in visiting:
        raise ValueError("delegation grant chain contains a cycle.")
    visiting.add(grant.grant_id)
    try:
        relation = relationships.get(grant.relationship_id)
        if relation is None:
            raise ValueError("access grant references an unknown relationship.")
        if (
            relation.source_entity_id != grant.grantor_entity_id
            or relation.target_entity_id != grant.grantee_entity_id
        ):
            raise ValueError("access grant direction does not match its relationship.")
        if not grant.active or not relation.active:
            return False
        if grant.valid_from and instant < datetime.fromisoformat(grant.valid_from):
            return False
        if grant.expires_at and instant >= datetime.fromisoformat(grant.expires_at):
            return False
        if max_status_age_seconds is not None:
            if grant.status_observed_at is None:
                return False
            observed = datetime.fromisoformat(grant.status_observed_at)
            age = (instant - observed).total_seconds()
            if age < 0 or age > max_status_age_seconds:
                return False

        if grant.parent_grant_id is None:
            return True

        parent = grants.get(grant.parent_grant_id)
        if parent is None:
            raise ValueError("delegated grant references an unknown parent grant.")
        if parent.grantee_entity_id != grant.grantor_entity_id:
            raise ValueError("delegated grantor must be the parent grant's grantee.")
        if parent.max_delegation_depth < 1:
            return False
        if grant.max_delegation_depth > parent.max_delegation_depth - 1:
            raise ValueError("delegation depth must strictly decrease at every hop.")
        if not set(grant.scopes).issubset(parent.delegable_scopes):
            raise ValueError("delegated scopes exceed the parent's explicitly delegable scopes.")
        if parent.valid_from and (
            grant.valid_from is None
            or datetime.fromisoformat(grant.valid_from) < datetime.fromisoformat(parent.valid_from)
        ):
            raise ValueError("delegated grant cannot begin before its parent grant.")
        if parent.expires_at and (
            grant.expires_at is None
            or datetime.fromisoformat(grant.expires_at) > datetime.fromisoformat(parent.expires_at)
        ):
            raise ValueError("delegated grant cannot outlive its parent grant.")

        issuer = next(
            (
                item for item in representations
                if item.principal_id == grant.issuer_principal_id
                and item.entity_id == grant.grantor_entity_id
                and item.active
            ),
            None,
        )
        if issuer is None or not set(grant.scopes).issubset(issuer.delegable_scopes):
            return False

        # Evaluate ancestors as current state; revoking/narrowing any parent
        # immediately makes the descendants ineffective in this resolver.
        return _grant_is_effective(
            parent,
            grants,
            relationships,
            representations,
            instant,
            max_status_age_seconds=max_status_age_seconds,
            visiting=visiting,
        )
    finally:
        visiting.remove(grant.grant_id)


def build_federated_access_context(
    principal_id: str,
    acting_entity_id: str,
    representations: Iterable[EntityRepresentation],
    relationships: Iterable[EntityRelationship],
    grants: Iterable[EntityAccessGrant],
    *,
    now: datetime | str | None = None,
    max_status_age_seconds: int | None = None,
) -> AccessContext:
    """Build an entity-specific context from direct and explicitly delegated grants.

    Relationships never confer access on their own. Delegation is possible
    only through an explicit parent grant with narrowing scopes, decreasing
    depth, valid time bounds, and a currently authorised issuer at each hop.
    There is no implicit traversal of the relationship graph.
    """
    principal = _identifier(principal_id, "principal_id")
    acting = _identifier(acting_entity_id, "acting_entity_id")
    instant = _current_time(now)
    if max_status_age_seconds is not None and (
        type(max_status_age_seconds) is not int or max_status_age_seconds < 1
    ):
        raise ValueError("max_status_age_seconds must be a positive integer or None.")

    representation_list = tuple(representations)
    matching_representations = [
        item for item in representation_list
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

    grant_map: dict[str, EntityAccessGrant] = {}
    for grant in grants:
        if grant.grant_id in grant_map:
            raise ValueError("duplicate grant_id.")
        grant_map[grant.grant_id] = grant

    for grant in grant_map.values():
        effective = _grant_is_effective(
            grant,
            grant_map,
            relationship_map,
            representation_list,
            instant,
            max_status_age_seconds=max_status_age_seconds,
        )
        if effective and grant.grantee_entity_id == acting:
            scopes.update(grant.scopes)

    return AccessContext(frozenset(scopes))


__all__ = [
    "EntityAccessGrant",
    "EntityRelationship",
    "EntityRepresentation",
    "build_federated_access_context",
]
