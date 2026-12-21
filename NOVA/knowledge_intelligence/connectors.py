"""Platform-neutral connector capability and authorization contracts.

Provider OAuth/API scopes, NOVA-enabled operations, and resource boundaries
are separate checks. A broad provider token never grants NOVA unrestricted
authority. Platform-specific features are preserved in the manifest rather
than discarded into a lowest-common-denominator connector.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Iterable

from .records import AccessContext

_NAME_RE = re.compile(r"^[a-z][a-z0-9_.:-]{0,127}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,31}$")
_RESOURCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/+-]{0,255}$")
_CATEGORIES = frozenset({"read", "write", "admin", "security", "automation"})


def _name(value: str, field: str) -> str:
    if not isinstance(value, str) or not _NAME_RE.fullmatch(value.strip()):
        raise ValueError(f"{field} must be a valid lower-case capability identifier.")
    return value.strip()


def _resource(value: str) -> str:
    if not isinstance(value, str) or not _RESOURCE_RE.fullmatch(value.strip()):
        raise ValueError("resource references must be exact, non-wildcard identifiers.")
    return value.strip()


def _scope_set(values: Iterable[str], field: str) -> frozenset[str]:
    result = set()
    for value in values:
        if not isinstance(value, str) or not value.strip() or "*" in value:
            raise ValueError(f"{field} must contain explicit, non-wildcard strings.")
        result.add(value.strip())
    return frozenset(result)


def _instant(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("authorization expiry must be an ISO-8601 timestamp.") from exc
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("authorization expiry must include a timezone offset.")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class CapabilitySpec:
    """One normalized operation exposed by a platform connector."""

    name: str
    category: str = "read"
    provider_scopes: tuple[str, ...] = ()
    requires_confirmation: bool = False
    provider_token_types: tuple[str, ...] = ()
    required_entitlements: tuple[str, ...] = ()
    provider_requirements: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _name(self.name, "capability name"))
        if self.category not in _CATEGORIES:
            raise ValueError(f"category must be one of: {', '.join(sorted(_CATEGORIES))}.")
        object.__setattr__(self, "provider_scopes", tuple(sorted(_scope_set(self.provider_scopes, "provider_scopes"))))
        if not isinstance(self.requires_confirmation, bool):
            raise ValueError("requires_confirmation must be a boolean.")
        token_types = tuple(sorted(_scope_set(self.provider_token_types, "provider_token_types")))
        if any(not re.fullmatch(r"[a-z][a-z0-9_.:-]{0,63}", item) for item in token_types):
            raise ValueError("provider_token_types must be lower-case token-type identifiers.")
        object.__setattr__(self, "provider_token_types", token_types)
        object.__setattr__(
            self, "required_entitlements",
            tuple(sorted(_scope_set(self.required_entitlements, "required_entitlements"))),
        )
        object.__setattr__(
            self, "provider_requirements",
            tuple(sorted(_scope_set(self.provider_requirements, "provider_requirements"))),
        )


@dataclass(frozen=True)
class ConnectorManifest:
    """A connector's supported common operations and native feature mappings."""

    platform_id: str
    version: str
    capabilities: tuple[CapabilitySpec, ...]
    native_features: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        platform = _name(self.platform_id, "platform_id")
        if not isinstance(self.version, str) or not _VERSION_RE.fullmatch(self.version.strip()):
            raise ValueError("version must be a non-empty, bounded version identifier.")
        object.__setattr__(self, "platform_id", platform)
        object.__setattr__(self, "version", self.version.strip())
        names = [item.name for item in self.capabilities]
        if len(names) != len(set(names)):
            raise ValueError("connector capability names must be unique.")
        known = set(names)
        normalized_features: list[tuple[str, str]] = []
        seen_features: set[str] = set()
        for native_name, capability_name in self.native_features:
            native = _name(native_name, "native feature")
            canonical = _name(capability_name, "native feature capability")
            if native in seen_features:
                raise ValueError("native feature names must be unique.")
            if canonical not in known:
                raise ValueError("native feature maps to an unsupported connector capability.")
            seen_features.add(native)
            normalized_features.append((native, canonical))
        object.__setattr__(self, "native_features", tuple(sorted(normalized_features)))

    def capability(self, name: str) -> CapabilitySpec | None:
        normalized = _name(name, "capability name")
        return next((item for item in self.capabilities if item.name == normalized), None)


@dataclass(frozen=True)
class ConnectorAuthorization:
    """One account's external grant plus NOVA's narrower enablement decision.

    resource_refs are exact identifiers (for example, a Slack DM/channel,
    Discord guild, or GitHub repository). Wildcards are rejected.
    """

    platform_id: str
    account_ref: str
    provider_scopes: frozenset[str]
    enabled_capabilities: frozenset[str]
    resource_refs: frozenset[str]
    expires_at: str | None = None
    authorization_ref: str | None = None
    provider_token_type: str | None = None
    verified_entitlements: frozenset[str] = frozenset()
    verified_requirements: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "platform_id", _name(self.platform_id, "platform_id"))
        object.__setattr__(self, "account_ref", _resource(self.account_ref))
        object.__setattr__(self, "provider_scopes", _scope_set(self.provider_scopes, "provider_scopes"))
        object.__setattr__(
            self, "enabled_capabilities",
            frozenset(_name(value, "enabled capability") for value in self.enabled_capabilities),
        )
        resources = frozenset(_resource(value) for value in self.resource_refs)
        if not resources:
            raise ValueError("at least one exact resource_ref is required.")
        object.__setattr__(self, "resource_refs", resources)
        expiry = _instant(self.expires_at)
        object.__setattr__(self, "expires_at", expiry.isoformat() if expiry else None)
        if self.authorization_ref is not None:
            object.__setattr__(self, "authorization_ref", _resource(self.authorization_ref))
        if self.provider_token_type is not None:
            token_type = self.provider_token_type.strip() if isinstance(self.provider_token_type, str) else ""
            if not re.fullmatch(r"[a-z][a-z0-9_.:-]{0,63}", token_type):
                raise ValueError("provider_token_type must be a lower-case token-type identifier.")
            object.__setattr__(self, "provider_token_type", token_type)
        object.__setattr__(
            self, "verified_entitlements",
            _scope_set(self.verified_entitlements, "verified_entitlements"),
        )
        object.__setattr__(
            self, "verified_requirements",
            _scope_set(self.verified_requirements, "verified_requirements"),
        )

    def permits(
        self,
        manifest: ConnectorManifest,
        capability: str,
        resource_ref: str,
        *,
        now: datetime | str | None = None,
        confirmed: bool = False,
    ) -> bool:
        if manifest.platform_id != self.platform_id:
            return False
        spec = manifest.capability(capability)
        if spec is None or spec.name not in self.enabled_capabilities:
            return False
        if not set(spec.provider_scopes).issubset(self.provider_scopes):
            return False
        if spec.provider_token_types and self.provider_token_type not in spec.provider_token_types:
            return False
        if not set(spec.required_entitlements).issubset(self.verified_entitlements):
            return False
        if not set(spec.provider_requirements).issubset(self.verified_requirements):
            return False
        if _resource(resource_ref) not in self.resource_refs:
            return False
        expiry = _instant(self.expires_at)
        instant = _instant(now) if now is not None else datetime.now(timezone.utc)
        if expiry is not None and instant >= expiry:
            return False
        if spec.requires_confirmation and not confirmed:
            return False
        return True

    def require(
        self,
        manifest: ConnectorManifest,
        capability: str,
        resource_ref: str,
        *,
        now: datetime | str | None = None,
        confirmed: bool = False,
    ) -> None:
        if not self.permits(
            manifest, capability, resource_ref, now=now, confirmed=confirmed
        ):
            raise PermissionError(
                "connector operation is not authorised for this platform, capability, "
                "resource, provider scope, expiry, or confirmation state."
            )



def authorize_connector_operation(
    manifest: ConnectorManifest,
    authorization: ConnectorAuthorization,
    capability: str,
    resource_ref: str,
    entity_access: AccessContext,
    required_entity_scopes: Iterable[str],
    *,
    now: datetime | str | None = None,
    confirmed: bool = False,
) -> bool:
    """Require both platform/NOVA connector permission and entity authority.

    A platform token cannot substitute for institutional authority. Likewise,
    an entity role cannot override missing provider scopes or a resource
    boundary. Every operation must name at least one entity-level scope.
    """
    if not isinstance(entity_access, AccessContext):
        raise TypeError("entity_access must be an AccessContext.")
    required = AccessContext(frozenset(required_entity_scopes)).granted_scopes
    if not required:
        raise ValueError("operations must declare at least one required entity scope.")
    authorization.require(
        manifest, capability, resource_ref, now=now, confirmed=confirmed
    )
    if not required.issubset(entity_access.granted_scopes):
        raise PermissionError("acting entity lacks the required entity-level operation scope.")
    return True


class ConnectorRegistry:
    """In-memory manifest registry; credentials and tokens are never stored here."""

    def __init__(self, manifests: Iterable[ConnectorManifest] = ()) -> None:
        self._manifests: dict[str, ConnectorManifest] = {}
        for manifest in manifests:
            self.register(manifest)

    def register(self, manifest: ConnectorManifest) -> None:
        if not isinstance(manifest, ConnectorManifest):
            raise TypeError("only ConnectorManifest instances can be registered.")
        if manifest.platform_id in self._manifests:
            raise ValueError("a connector manifest for this platform is already registered.")
        self._manifests[manifest.platform_id] = manifest

    def get(self, platform_id: str) -> ConnectorManifest:
        normalized = _name(platform_id, "platform_id")
        try:
            return self._manifests[normalized]
        except KeyError as exc:
            raise KeyError(f"no connector manifest registered for {normalized!r}.") from exc

    def platforms(self) -> tuple[str, ...]:
        return tuple(sorted(self._manifests))


__all__ = [
    "CapabilitySpec",
    "ConnectorAuthorization",
    "ConnectorManifest",
    "ConnectorRegistry",
    "authorize_connector_operation",
]
