"""SQLite-backed lifecycle registry for pre-authored, governed response rules.

The registry reuses the existing SQLiteKnowledgeStore connection and requires
HSIANGovernanceResolver to verify signed collective evidence before registration
or lifecycle changes. Trust-anchor provisioning remains an external prerequisite.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3
from typing import Iterable

from .governance import GovernanceRevocation, GovernanceStatusSnapshot, HSIANGovernanceResolver
from .representative import ResponseRule, _aware


class RuleRegistryError(ValueError):
    """A response rule lifecycle operation is invalid or conflicts."""


def _timestamp(value: datetime) -> str:
    return _aware(value, "recorded_at").isoformat()


def _rule_payload(rule: ResponseRule) -> str:
    return json.dumps(
        {
            "rule_id": rule.rule_id,
            "trigger_phrases": list(rule.trigger_phrases),
            "response_text": rule.response_text,
            "authority_ref": rule.authority_ref,
            "approval_ref": rule.approval_ref,
            "required_scopes": list(rule.required_scopes),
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
        },
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _rule_from_payload(payload: str) -> ResponseRule:
    value = json.loads(payload)
    value["trigger_phrases"] = tuple(value["trigger_phrases"])
    value["required_scopes"] = tuple(value["required_scopes"])
    value.setdefault("risk_class", "review_required")
    value.setdefault("organ_ref", None)
    value.setdefault("represented_entity_ref", None)
    value.setdefault("allowed_audiences", ())
    value.setdefault("allowed_platforms", ())
    value.setdefault("allowed_resource_refs", ())
    value.setdefault("allowed_operations", ())
    value.setdefault("allowed_capabilities", ())
    for field in ("allowed_audiences", "allowed_platforms", "allowed_resource_refs",
                  "allowed_operations", "allowed_capabilities"):
        value[field] = tuple(value[field])
    for field in ("effective_at", "expires_at"):
        if value[field] is not None:
            value[field] = datetime.fromisoformat(value[field])
    return ResponseRule(**value)


class SQLiteResponseRuleRegistry:
    """Append-only audited lifecycle over the knowledge store's SQLite DB."""

    def __init__(self, knowledge_store) -> None:
        db = getattr(knowledge_store, "_db", None)
        if not isinstance(db, sqlite3.Connection):
            raise TypeError("knowledge_store must be an existing SQLiteKnowledgeStore.")
        self._db = db
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS response_rules (
                rule_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('active', 'revoked', 'superseded')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                superseded_by TEXT
            );
            CREATE INDEX IF NOT EXISTS response_rules_status_idx
                ON response_rules(status);
            CREATE TABLE IF NOT EXISTS response_rule_events (
                event_id TEXT PRIMARY KEY,
                rule_id TEXT NOT NULL,
                event_type TEXT NOT NULL CHECK(event_type IN ('registered', 'revoked', 'superseded')),
                recorded_at TEXT NOT NULL,
                actor_ref TEXT NOT NULL,
                decision_ref TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS response_rule_events_rule_idx
                ON response_rule_events(rule_id, recorded_at);
            CREATE TRIGGER IF NOT EXISTS response_rule_events_no_update
                BEFORE UPDATE ON response_rule_events
                BEGIN SELECT RAISE(ABORT, 'response rule audit events are immutable'); END;
            CREATE TRIGGER IF NOT EXISTS response_rule_events_no_delete
                BEFORE DELETE ON response_rule_events
                BEGIN SELECT RAISE(ABORT, 'response rule audit events are immutable'); END;
            """
        )

    @staticmethod
    def _actor(value: str, field: str) -> str:
        if not isinstance(value, str) or not value.strip() or len(value.encode("utf-8")) > 256:
            raise RuleRegistryError(f"{field} must be a non-empty reference within 256 bytes.")
        return value.strip()

    def _event(self, rule_id: str, event_type: str, recorded_at: str,
               actor_ref: str, decision_ref: str, detail: str = "") -> None:
        import uuid
        self._db.execute(
            "INSERT INTO response_rule_events "
            "(event_id, rule_id, event_type, recorded_at, actor_ref, decision_ref, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (f"rule-event:{uuid.uuid4().hex}", rule_id, event_type,
             recorded_at, actor_ref, decision_ref, detail[:512]),
        )

    def register(
        self,
        rule: ResponseRule,
        *,
        recorded_at: datetime,
        actor_ref: str,
        governance_resolver: HSIANGovernanceResolver,
        authority_mandates: Iterable,
        approval_decisions: Iterable,
        status_snapshot: GovernanceStatusSnapshot,
        revocations: Iterable[GovernanceRevocation] = (),
    ) -> tuple[str, ...]:
        """Register only after cryptographic mandate/quorum verification."""
        if not isinstance(rule, ResponseRule):
            raise RuleRegistryError("rule must be a ResponseRule.")
        if not isinstance(governance_resolver, HSIANGovernanceResolver):
            raise RuleRegistryError("a configured HSIANGovernanceResolver is required.")
        at = _timestamp(recorded_at)
        actor = self._actor(actor_ref, "actor_ref")
        resolution = governance_resolver.resolve_rule(
            rule,
            authority_mandates,
            approval_decisions,
            status_snapshot=status_snapshot,
            revocations=revocations,
            now=recorded_at,
        )
        if not resolution.authorised:
            raise RuleRegistryError("Governance approval was not verified: " + resolution.reason)
        payload = _rule_payload(rule)
        overlaps: set[str] = set()
        self._db.execute("BEGIN IMMEDIATE")
        try:
            existing = self._db.execute(
                "SELECT payload_json FROM response_rules WHERE rule_id = ?", (rule.rule_id,)
            ).fetchone()
            if existing:
                if existing["payload_json"] != payload:
                    raise RuleRegistryError("rule_id already exists with different immutable content.")
                raise RuleRegistryError("rule_id is already registered; registration is not an update.")
            active = self._db.execute(
                "SELECT rule_id, payload_json FROM response_rules WHERE status = 'active'"
            ).fetchall()
            triggers = set(rule.trigger_phrases)
            for row in active:
                other = _rule_from_payload(row["payload_json"])
                if triggers.intersection(other.trigger_phrases):
                    overlaps.add(row["rule_id"])
            self._db.execute(
                "INSERT INTO response_rules "
                "(rule_id, payload_json, status, created_at, updated_at) VALUES (?, ?, 'active', ?, ?)",
                (rule.rule_id, payload, at, at),
            )
            detail = (
                "verified collective approvers=" + ",".join(resolution.approver_ids)
                + "; evidence_refs=" + ",".join(resolution.evidence_refs)
                + "; overlapping triggers: " + ",".join(sorted(overlaps))
            )
            self._event(rule.rule_id, "registered", at, actor, resolution.approval_ref, detail)
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise
        return tuple(sorted(overlaps))

    def revoke(
        self, rule_id: str, *, recorded_at: datetime, actor_ref: str,
        governance_resolver: HSIANGovernanceResolver,
        revocation: GovernanceRevocation,
        status_snapshot: GovernanceStatusSnapshot,
        revocations: Iterable[GovernanceRevocation],
    ) -> None:
        at = _timestamp(recorded_at)
        actor = self._actor(actor_ref, "actor_ref")
        if not isinstance(governance_resolver, HSIANGovernanceResolver):
            raise RuleRegistryError("a configured HSIANGovernanceResolver is required.")
        if not governance_resolver.verify_revocation(
            revocation, status_snapshot=status_snapshot, revocations=revocations, now=recorded_at
        ):
            raise RuleRegistryError("governance revocation was not verified.")
        self._db.execute("BEGIN IMMEDIATE")
        try:
            row = self._db.execute(
                "SELECT status, payload_json FROM response_rules WHERE rule_id = ?", (rule_id,)
            ).fetchone()
            if row is None or row["status"] != "active":
                raise RuleRegistryError("Only an active rule can be revoked.")
            stored_rule = _rule_from_payload(row["payload_json"])
            if revocation.target_ref not in {rule_id, stored_rule.approval_ref}:
                raise RuleRegistryError("signed revocation does not target this rule or its approval.")
            self._db.execute(
                "UPDATE response_rules SET status='revoked', updated_at=? WHERE rule_id=?",
                (at, rule_id),
            )
            self._event(rule_id, "revoked", at, actor, revocation.reason_ref,
                        "signed root revocation target=" + revocation.target_ref)
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

    def supersede(
        self, old_rule_id: str, new_rule_id: str, *,
        recorded_at: datetime, actor_ref: str,
        governance_resolver: HSIANGovernanceResolver,
        revocation: GovernanceRevocation,
        status_snapshot: GovernanceStatusSnapshot,
        revocations: Iterable[GovernanceRevocation],
    ) -> None:
        if old_rule_id == new_rule_id:
            raise RuleRegistryError("A rule cannot supersede itself.")
        at = _timestamp(recorded_at)
        actor = self._actor(actor_ref, "actor_ref")
        if not isinstance(governance_resolver, HSIANGovernanceResolver):
            raise RuleRegistryError("a configured HSIANGovernanceResolver is required.")
        if not governance_resolver.verify_revocation(
            revocation, status_snapshot=status_snapshot, revocations=revocations, now=recorded_at
        ):
            raise RuleRegistryError("governance revocation was not verified.")
        self._db.execute("BEGIN IMMEDIATE")
        try:
            old = self._db.execute(
                "SELECT status, payload_json FROM response_rules WHERE rule_id=?", (old_rule_id,)
            ).fetchone()
            new = self._db.execute(
                "SELECT status FROM response_rules WHERE rule_id=?", (new_rule_id,)
            ).fetchone()
            if old is None or old["status"] != "active":
                raise RuleRegistryError("Only an active existing rule can be superseded.")
            if new is None or new["status"] != "active":
                raise RuleRegistryError("The replacement rule must already be active.")
            stored_old = _rule_from_payload(old["payload_json"])
            if revocation.target_ref not in {old_rule_id, stored_old.approval_ref}:
                raise RuleRegistryError("signed revocation does not target the rule being superseded.")
            self._db.execute(
                "UPDATE response_rules SET status='superseded', updated_at=?, superseded_by=? WHERE rule_id=?",
                (at, new_rule_id, old_rule_id),
            )
            self._event(old_rule_id, "superseded", at, actor, revocation.reason_ref,
                        "signed root revocation target=" + revocation.target_ref + "; superseded_by=" + new_rule_id)
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

    def active_rules(self) -> tuple[ResponseRule, ...]:
        rows = self._db.execute(
            "SELECT payload_json FROM response_rules WHERE status='active' ORDER BY rule_id"
        ).fetchall()
        return tuple(_rule_from_payload(row["payload_json"]) for row in rows)

    def status(self, rule_id: str) -> str | None:
        row = self._db.execute(
            "SELECT status FROM response_rules WHERE rule_id=?", (rule_id,)
        ).fetchone()
        return row["status"] if row else None

    def events(self, rule_id: str) -> tuple[dict, ...]:
        rows = self._db.execute(
            "SELECT event_id, rule_id, event_type, recorded_at, actor_ref, decision_ref, detail "
            "FROM response_rule_events WHERE rule_id=? ORDER BY rowid",
            (rule_id,),
        ).fetchall()
        return tuple(dict(row) for row in rows)
