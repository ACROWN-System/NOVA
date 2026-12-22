"""Cryptographically verified, fail-closed HSIAN governance evidence.

This module verifies signed mandates and multi-approver decisions against
out-of-band pinned public keys. It does not create trust roots, appoint members,
or decide the legitimate HSIAN quorum. No verifier or trust keys are bundled.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Iterable, Protocol


_DOMAIN = b"NOVA-HSIAN-GOVERNANCE-V1\x00"
_APPROVAL_SCOPE = "response_rule:approve"
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/+-]{0,159}$")
_MAX_SIGNATURE_BYTES = 128
MAX_STATUS_SNAPSHOT_SECONDS = 300


class GovernanceResolutionError(PermissionError):
    """Governance evidence is missing, invalid, stale, revoked, or insufficient."""


class SignatureVerifier(Protocol):
    """A trusted cryptographic backend; implementations must verify, never sign."""

    def verify(self, public_key: bytes, message: bytes, signature: bytes) -> bool:
        ...


class Ed25519SignatureVerifier:
    """Ed25519 verification backed by the maintained 'cryptography' package.

    The dependency is imported only when this verifier is used. There is no
    insecure fallback if the package is unavailable.
    """

    def verify(self, public_key: bytes, message: bytes, signature: bytes) -> bool:
        if not isinstance(public_key, bytes) or len(public_key) != 32:
            raise GovernanceResolutionError("Ed25519 public key must be exactly 32 bytes.")
        if not isinstance(signature, bytes) or len(signature) != 64:
            raise GovernanceResolutionError("Ed25519 signature must be exactly 64 bytes.")
        try:
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        except ImportError as exc:
            raise GovernanceResolutionError(
                "Ed25519 verification is unavailable: install the optional cryptography package."
            ) from exc
        try:
            Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
            return True
        except InvalidSignature:
            return False
        except (TypeError, ValueError):
            return False


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value.strip()):
        raise ValueError(f"{field} must be a valid bounded identifier.")
    return value.strip()


def _time(value: datetime | str, field: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp.") from exc
    else:
        raise ValueError(f"{field} must be a timezone-aware datetime or ISO-8601 string.")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone offset.")
    return parsed.astimezone(timezone.utc)


def _time_text(value: datetime | str, field: str) -> str:
    return _time(value, field).isoformat()


def _canonical(value: dict) -> bytes:
    try:
        return json.dumps(
            value, ensure_ascii=False, allow_nan=False,
            sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("Governance statement must be finite canonical JSON data.") from exc


def _signed_message(kind: str, value: dict) -> bytes:
    return _DOMAIN + kind.encode("ascii") + b"\x00" + _canonical(value)


def response_rule_digest(rule) -> str:
    """Hash every execution-relevant field of the immutable authored rule."""
    data = {
        "rule_id": rule.rule_id,
        "trigger_phrases": list(rule.trigger_phrases),
        "response_text": rule.response_text,
        "authority_ref": rule.authority_ref,
        "approval_ref": rule.approval_ref,
        "required_scopes": list(rule.required_scopes),
        "status": rule.status,
        "effective_at": rule.effective_at.isoformat() if rule.effective_at else None,
        "expires_at": rule.expires_at.isoformat() if rule.expires_at else None,
        "risk_class": rule.risk_class,
        "organ_ref": rule.organ_ref,
        "represented_entity_ref": rule.represented_entity_ref,
        "allowed_audiences": list(rule.allowed_audiences),
        "allowed_platforms": list(rule.allowed_platforms),
        "allowed_resource_refs": list(rule.allowed_resource_refs),
        "allowed_operations": list(rule.allowed_operations),
        "allowed_capabilities": list(rule.allowed_capabilities),
    }
    return hashlib.sha256(_canonical(data)).hexdigest()


@dataclass(frozen=True)
class TrustedGovernanceKey:
    """An out-of-band pinned public key; never load trust anchors from evidence."""

    key_id: str
    principal_id: str
    role: str
    public_key: bytes
    active: bool = True
    valid_from: datetime | None = None
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "key_id", _identifier(self.key_id, "key_id"))
        object.__setattr__(self, "principal_id", _identifier(self.principal_id, "principal_id"))
        if self.role not in {"root", "approver"}:
            raise ValueError("trusted key role must be 'root' or 'approver'.")
        if not isinstance(self.public_key, bytes) or len(self.public_key) != 32:
            raise ValueError("Ed25519 public_key must be exactly 32 bytes.")
        if not isinstance(self.active, bool):
            raise ValueError("active must be a boolean.")
        if self.valid_from is not None:
            object.__setattr__(self, "valid_from", _time(self.valid_from, "valid_from"))
        if self.expires_at is not None:
            object.__setattr__(self, "expires_at", _time(self.expires_at, "expires_at"))
        if self.valid_from and self.expires_at and self.expires_at <= self.valid_from:
            raise ValueError("trusted key expires_at must be later than valid_from.")


@dataclass(frozen=True)
class AuthorityMandate:
    """Collectively root-signed mandate defining eligible approvers and quorum."""

    authority_ref: str
    entity_ref: str
    scopes: tuple[str, ...]
    eligible_approvers: tuple[str, ...]
    minimum_approvals: int
    issued_at: datetime
    expires_at: datetime
    root_signatures: tuple[ApprovalSignature, ...]

    def __post_init__(self) -> None:
        for field in ("authority_ref", "entity_ref"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        scopes = tuple(sorted(set(_identifier(x, "scope") for x in self.scopes)))
        eligible = tuple(sorted(set(_identifier(x, "eligible_approver") for x in self.eligible_approvers)))
        if _APPROVAL_SCOPE not in scopes:
            raise ValueError("mandate must explicitly include response_rule:approve.")
        if len(eligible) < 2:
            raise ValueError("a collective mandate must name at least two distinct eligible approvers.")
        if type(self.minimum_approvals) is not int or not 2 <= self.minimum_approvals <= len(eligible):
            raise ValueError("minimum_approvals must be between 2 and the eligible approver count.")
        issued = _time(self.issued_at, "issued_at")
        expires = _time(self.expires_at, "expires_at")
        if expires <= issued:
            raise ValueError("mandate expires_at must be later than issued_at.")
        signatures = tuple(self.root_signatures)
        if len(signatures) < 2 or any(not isinstance(x, ApprovalSignature) for x in signatures):
            raise ValueError("mandate issuance requires at least two distinct governance-root signatures.")
        if len({x.principal_id for x in signatures}) != len(signatures):
            raise ValueError("mandate root signatures must come from distinct principals.")
        if len({x.key_id for x in signatures}) != len(signatures):
            raise ValueError("mandate root signatures must use distinct trusted keys.")
        object.__setattr__(self, "scopes", scopes)
        object.__setattr__(self, "eligible_approvers", eligible)
        object.__setattr__(self, "issued_at", issued)
        object.__setattr__(self, "expires_at", expires)
        object.__setattr__(self, "root_signatures", signatures)

    def statement(self) -> dict:
        return {
            "authority_ref": self.authority_ref,
            "entity_ref": self.entity_ref,
            "scopes": list(self.scopes),
            "eligible_approvers": list(self.eligible_approvers),
            "minimum_approvals": self.minimum_approvals,
            "issued_at": self.issued_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
        }

    def signing_bytes(self) -> bytes:
        return _signed_message("authority-mandate", self.statement())


@dataclass(frozen=True)
class ApprovalSignature:
    principal_id: str
    key_id: str
    signature: bytes

    def __post_init__(self) -> None:
        object.__setattr__(self, "principal_id", _identifier(self.principal_id, "principal_id"))
        object.__setattr__(self, "key_id", _identifier(self.key_id, "key_id"))
        if not isinstance(self.signature, bytes) or not 1 <= len(self.signature) <= _MAX_SIGNATURE_BYTES:
            raise ValueError("approval signature must be bounded bytes.")


@dataclass(frozen=True)
class ApprovalDecision:
    """A decision signed by distinct approvers over one exact rule digest."""

    decision_ref: str
    authority_ref: str
    rule_digest: str
    status: str
    issued_at: datetime
    expires_at: datetime
    evidence_refs: tuple[str, ...]
    signatures: tuple[ApprovalSignature, ...]

    def __post_init__(self) -> None:
        for field in ("decision_ref", "authority_ref"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        if not isinstance(self.rule_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", self.rule_digest):
            raise ValueError("rule_digest must be a lowercase SHA-256 hex digest.")
        if self.status != "approved":
            raise ValueError("only an explicit approved decision can be represented.")
        issued = _time(self.issued_at, "issued_at")
        expires = _time(self.expires_at, "expires_at")
        if expires <= issued:
            raise ValueError("decision expires_at must be later than issued_at.")
        evidence = tuple(sorted(set(_identifier(x, "evidence_ref") for x in self.evidence_refs)))
        if not evidence:
            raise ValueError("an approval decision must reference at least one evidence record.")
        signatures = tuple(self.signatures)
        if len(signatures) < 2 or any(not isinstance(x, ApprovalSignature) for x in signatures):
            raise ValueError("decision must contain at least two distinct approver signatures.")
        if len({x.principal_id for x in signatures}) != len(signatures):
            raise ValueError("decision signatures must come from distinct principals.")
        if len({x.key_id for x in signatures}) != len(signatures):
            raise ValueError("decision signatures must use distinct trusted keys.")
        object.__setattr__(self, "issued_at", issued)
        object.__setattr__(self, "expires_at", expires)
        object.__setattr__(self, "evidence_refs", evidence)
        object.__setattr__(self, "signatures", signatures)

    def statement(self) -> dict:
        return {
            "decision_ref": self.decision_ref,
            "authority_ref": self.authority_ref,
            "rule_digest": self.rule_digest,
            "status": self.status,
            "issued_at": self.issued_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "evidence_refs": list(self.evidence_refs),
        }

    def signing_bytes(self) -> bytes:
        return _signed_message("approval-decision", self.statement())


@dataclass(frozen=True)
class GovernanceRevocation:
    """A revocation requiring two distinct pinned governance-root signatures."""

    target_ref: str
    revoked_at: datetime
    reason_ref: str
    signatures: tuple[ApprovalSignature, ...]

    def __post_init__(self) -> None:
        for field in ("target_ref", "reason_ref"):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        object.__setattr__(self, "revoked_at", _time(self.revoked_at, "revoked_at"))
        signatures = tuple(self.signatures)
        if len(signatures) < 2 or any(not isinstance(x, ApprovalSignature) for x in signatures):
            raise ValueError("revocation requires at least two distinct governance-root signatures.")
        if len({x.principal_id for x in signatures}) != len(signatures):
            raise ValueError("revocation signatures must come from distinct principals.")
        if len({x.key_id for x in signatures}) != len(signatures):
            raise ValueError("revocation signatures must use distinct trusted keys.")
        object.__setattr__(self, "signatures", signatures)

    def statement(self) -> dict:
        return {
            "target_ref": self.target_ref,
            "revoked_at": self.revoked_at.isoformat(),
            "reason_ref": self.reason_ref,
        }

    def signing_bytes(self) -> bytes:
        return _signed_message("governance-revocation", self.statement())


def governance_revocations_digest(revocations: Iterable[GovernanceRevocation]) -> str:
    """Digest the complete canonical revocation set, including its signatures."""
    records = []
    for item in revocations:
        if not isinstance(item, GovernanceRevocation):
            raise ValueError("revocation bundle contains an invalid record.")
        records.append({
            "statement": item.statement(),
            "signatures": [
                {
                    "principal_id": sig.principal_id,
                    "key_id": sig.key_id,
                    "signature_hex": sig.signature.hex(),
                }
                for sig in sorted(item.signatures, key=lambda value: (value.principal_id, value.key_id))
            ],
        })
    records.sort(key=_canonical)
    return hashlib.sha256(_canonical({"revocations": records})).hexdigest()


@dataclass(frozen=True)
class GovernanceStatusSnapshot:
    """Short-lived, multi-root-signed assertion of a complete revocation set."""

    snapshot_ref: str
    issued_at: datetime
    expires_at: datetime
    revocations_digest: str
    signatures: tuple[ApprovalSignature, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "snapshot_ref", _identifier(self.snapshot_ref, "snapshot_ref"))
        if not isinstance(self.revocations_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", self.revocations_digest):
            raise ValueError("revocations_digest must be a lowercase SHA-256 hex digest.")
        issued = _time(self.issued_at, "issued_at")
        expires = _time(self.expires_at, "expires_at")
        lifetime = (expires - issued).total_seconds()
        if lifetime <= 0 or lifetime > MAX_STATUS_SNAPSHOT_SECONDS:
            raise ValueError(f"status snapshot lifetime must be between 1 and {MAX_STATUS_SNAPSHOT_SECONDS} seconds.")
        signatures = tuple(self.signatures)
        if len(signatures) < 2 or any(not isinstance(x, ApprovalSignature) for x in signatures):
            raise ValueError("status snapshot requires at least two distinct governance-root signatures.")
        if len({x.principal_id for x in signatures}) != len(signatures):
            raise ValueError("status snapshot signatures must come from distinct principals.")
        if len({x.key_id for x in signatures}) != len(signatures):
            raise ValueError("status snapshot signatures must use distinct trusted keys.")
        object.__setattr__(self, "issued_at", issued)
        object.__setattr__(self, "expires_at", expires)
        object.__setattr__(self, "signatures", signatures)

    def statement(self) -> dict:
        return {
            "snapshot_ref": self.snapshot_ref,
            "issued_at": self.issued_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "revocations_digest": self.revocations_digest,
        }

    def signing_bytes(self) -> bytes:
        return _signed_message("governance-status-snapshot", self.statement())


@dataclass(frozen=True)
class GovernanceResolution:
    authorised: bool
    authority_ref: str | None = None
    approval_ref: str | None = None
    approver_ids: tuple[str, ...] = ()
    scopes: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    reason: str = ""


class HSIANGovernanceResolver:
    """Verify the current mandate and collective decision for an exact rule.

    The supplied key set is trusted only when it is provisioned independently
    of the mandate/decision bundle (for example, a pinned root-key file delivered
    through a separately controlled key ceremony). A key included in a bundle
    never becomes trusted merely by being present in that bundle.
    """

    def __init__(
        self,
        trusted_keys: Iterable[TrustedGovernanceKey],
        verifier: SignatureVerifier,
        *,
        expected_entity_ref: str,
        minimum_root_signatures: int,
    ):
        if verifier is None or not callable(getattr(verifier, "verify", None)):
            raise TypeError("a cryptographic signature verifier is required.")
        if type(minimum_root_signatures) is not int or minimum_root_signatures < 2:
            raise ValueError("minimum_root_signatures must be an integer of at least 2.")
        self.expected_entity_ref = _identifier(expected_entity_ref, "expected_entity_ref")
        self.minimum_root_signatures = minimum_root_signatures
        keys = tuple(trusted_keys)
        if not keys or any(not isinstance(x, TrustedGovernanceKey) for x in keys):
            raise ValueError("trusted_keys must contain pinned TrustedGovernanceKey entries.")
        if len({x.key_id for x in keys}) != len(keys):
            raise ValueError("trusted key IDs must be unique.")
        if len({x.public_key for x in keys}) != len(keys):
            raise ValueError("trusted public keys must be unique; one key cannot represent multiple principals or roles.")
        root_principals = {x.principal_id for x in keys if x.role == "root"}
        approver_principals = {x.principal_id for x in keys if x.role == "approver"}
        if root_principals.intersection(approver_principals):
            raise ValueError("governance-root and response-approver roles must be held by distinct principals.")
        self._keys = {x.key_id: x for x in keys}
        self._verifier = verifier

    def _key(self, key_id: str, role: str, now: datetime) -> TrustedGovernanceKey:
        key = self._keys.get(key_id)
        if key is None or not key.active or key.role != role:
            raise GovernanceResolutionError("signing key is not a currently trusted key for this role.")
        if key.valid_from and now < key.valid_from:
            raise GovernanceResolutionError("signing key is not yet valid.")
        if key.expires_at and now >= key.expires_at:
            raise GovernanceResolutionError("signing key has expired.")
        return key

    def _verify(self, key: TrustedGovernanceKey, message: bytes, signature: bytes) -> None:
        try:
            valid = self._verifier.verify(key.public_key, message, signature)
        except GovernanceResolutionError:
            raise
        except Exception as exc:
            raise GovernanceResolutionError("cryptographic signature verification failed closed.") from exc
        if valid is not True:
            raise GovernanceResolutionError("governance signature is invalid.")

    def _verify_status_snapshot(self, snapshot: GovernanceStatusSnapshot,
                                revocations: Iterable[GovernanceRevocation],
                                now: datetime) -> tuple[GovernanceRevocation, ...]:
        if not isinstance(snapshot, GovernanceStatusSnapshot):
            raise GovernanceResolutionError("a signed governance status snapshot is required.")
        records = tuple(revocations)
        if snapshot.revocations_digest != governance_revocations_digest(records):
            raise GovernanceResolutionError("revocation bundle does not match the signed complete-status snapshot.")
        if not snapshot.issued_at <= now < snapshot.expires_at:
            raise GovernanceResolutionError("governance status snapshot is outside its short validity window.")
        self._verify_root_quorum(snapshot.signatures, snapshot.signing_bytes(), now)
        return records

    def _verify_revocations(self, revocations: Iterable[GovernanceRevocation], now: datetime) -> set[str]:
        revoked: set[str] = set()
        for item in revocations:
            if not isinstance(item, GovernanceRevocation):
                raise GovernanceResolutionError("revocation bundle contains an invalid record.")
            self._verify_root_quorum(item.signatures, item.signing_bytes(), now)
            if item.revoked_at > now:
                continue
            revoked.add(item.target_ref)
        return revoked

    def _verify_root_quorum(self, signatures: tuple[ApprovalSignature, ...],
                            message: bytes, now: datetime) -> tuple[str, ...]:
        if len(signatures) < self.minimum_root_signatures:
            raise GovernanceResolutionError(
                f"at least {self.minimum_root_signatures} distinct governance-root signatures are required."
            )
        principals: set[str] = set()
        keys: set[str] = set()
        for item in signatures:
            if item.principal_id in principals or item.key_id in keys:
                raise GovernanceResolutionError("governance-root signatures must use distinct principals and keys.")
            key = self._key(item.key_id, "root", now)
            if key.principal_id != item.principal_id:
                raise GovernanceResolutionError("governance-root key does not match its principal reference.")
            self._verify(key, message, item.signature)
            principals.add(item.principal_id)
            keys.add(item.key_id)
        return tuple(sorted(principals))

    def verify_revocation(
        self,
        revocation: GovernanceRevocation,
        *,
        status_snapshot: GovernanceStatusSnapshot,
        revocations: Iterable[GovernanceRevocation],
        now: datetime,
    ) -> bool:
        """Verify that a revocation is root-signed and included in the current complete snapshot."""
        if not isinstance(revocation, GovernanceRevocation):
            raise GovernanceResolutionError("a signed GovernanceRevocation is required.")
        current = _time(now, "now")
        records = self._verify_status_snapshot(status_snapshot, revocations, current)
        if revocation not in records:
            raise GovernanceResolutionError("revocation is absent from the signed complete-status snapshot.")
        revoked = self._verify_revocations(records, current)
        if revocation.target_ref not in revoked:
            raise GovernanceResolutionError("revocation is not yet effective.")
        return True

    def resolve_rule(
        self,
        rule,
        mandates: Iterable[AuthorityMandate],
        decisions: Iterable[ApprovalDecision],
        *,
        status_snapshot: GovernanceStatusSnapshot,
        revocations: Iterable[GovernanceRevocation] = (),
        now: datetime,
    ) -> GovernanceResolution:
        """Return an authorised result only after every trust and quorum check."""
        try:
            current = _time(now, "now")
            revocation_records = self._verify_status_snapshot(status_snapshot, revocations, current)
            mandate_matches = tuple(
                item for item in mandates
                if isinstance(item, AuthorityMandate) and item.authority_ref == rule.authority_ref
            )
            decision_matches = tuple(
                item for item in decisions
                if isinstance(item, ApprovalDecision) and item.decision_ref == rule.approval_ref
            )
            if len(mandate_matches) != 1 or len(decision_matches) != 1:
                raise GovernanceResolutionError("exactly one matching mandate and approval decision are required.")
            mandate = mandate_matches[0]
            decision = decision_matches[0]
            revoked = self._verify_revocations(revocation_records, current)
            if rule.rule_id in revoked or mandate.authority_ref in revoked or decision.decision_ref in revoked:
                raise GovernanceResolutionError("mandate or approval decision has been revoked.")
            self._verify_root_quorum(mandate.root_signatures, mandate.signing_bytes(), current)
            if mandate.entity_ref != self.expected_entity_ref:
                raise GovernanceResolutionError("mandate entity does not match the resolver's pinned HSIAN entity.")
            if not mandate.issued_at <= current < mandate.expires_at:
                raise GovernanceResolutionError("collective authority mandate is outside its validity window.")
            if _APPROVAL_SCOPE not in mandate.scopes:
                raise GovernanceResolutionError("mandate does not authorise response-rule approval.")
            if not set(rule.required_scopes).issubset(mandate.scopes):
                raise GovernanceResolutionError("signed mandate does not include every scope required by this response rule.")
            if decision.authority_ref != mandate.authority_ref:
                raise GovernanceResolutionError("approval decision does not belong to the matching mandate.")
            if decision.rule_digest != response_rule_digest(rule):
                raise GovernanceResolutionError("approval decision is not bound to this exact response rule.")
            if not mandate.issued_at <= decision.issued_at <= current < decision.expires_at <= mandate.expires_at:
                raise GovernanceResolutionError("approval decision is outside the mandate validity window.")
            message = decision.signing_bytes()
            verified_principals: set[str] = set()
            for approval in decision.signatures:
                if approval.principal_id not in mandate.eligible_approvers:
                    raise GovernanceResolutionError("decision signer is not an eligible collective approver.")
                key = self._key(approval.key_id, "approver", current)
                if key.principal_id != approval.principal_id:
                    raise GovernanceResolutionError("approver key does not match the signed principal reference.")
                self._verify(key, message, approval.signature)
                verified_principals.add(approval.principal_id)
            if len(verified_principals) < mandate.minimum_approvals:
                raise GovernanceResolutionError("collective decision does not meet the signed minimum quorum.")
            return GovernanceResolution(
                True,
                authority_ref=mandate.authority_ref,
                approval_ref=decision.decision_ref,
                approver_ids=tuple(sorted(verified_principals)),
                scopes=mandate.scopes,
                evidence_refs=decision.evidence_refs,
                reason="Multi-root-signed mandate, current status snapshot, and exact-rule collective approval verified.",
            )
        except (GovernanceResolutionError, ValueError, TypeError, AttributeError) as exc:
            return GovernanceResolution(False, reason=str(exc) or "Governance resolution failed closed.")


__all__ = [
    "ApprovalDecision",
    "ApprovalSignature",
    "AuthorityMandate",
    "Ed25519SignatureVerifier",
    "GovernanceResolution",
    "GovernanceResolutionError",
    "GovernanceStatusSnapshot",
    "GovernanceRevocation",
    "HSIANGovernanceResolver",
    "TrustedGovernanceKey",
    "governance_revocations_digest",
    "response_rule_digest",
]
