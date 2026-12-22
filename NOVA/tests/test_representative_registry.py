import hashlib
import hmac
import sqlite3
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from NOVA.knowledge_intelligence.governance import (
    ApprovalDecision,
    ApprovalSignature,
    AuthorityMandate,
    GovernanceRevocation,
    GovernanceStatusSnapshot,
    HSIANGovernanceResolver,
    TrustedGovernanceKey,
    governance_revocations_digest,
    response_rule_digest,
)
from NOVA.knowledge_intelligence.local_store import SQLiteKnowledgeStore
from NOVA.knowledge_intelligence.representative import ResponseRule
from NOVA.knowledge_intelligence.representative_registry import (
    RuleRegistryError,
    SQLiteResponseRuleRegistry,
)


NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class TestOnlySignatureVerifier:
    """Test double only. Not a cryptographic algorithm for deployed use."""

    @staticmethod
    def sign(public_key, message):
        return hashlib.sha512(public_key + message).digest()

    def verify(self, public_key, message, signature):
        return hmac.compare_digest(self.sign(public_key, message), signature)


def make_rule(rule_id="rule-one", phrase="hello", answer="Hello.", approval="decision-one"):
    return ResponseRule(
        rule_id=rule_id,
        trigger_phrases=(phrase,),
        response_text=answer,
        authority_ref="authority:hsian:responses",
        approval_ref=approval,
    )


def signed_status_snapshot(revocations=()):
    verifier = TestOnlySignatureVerifier()
    snapshot = GovernanceStatusSnapshot(
        snapshot_ref="snapshot:registry:governance",
        issued_at=NOW - timedelta(seconds=60),
        expires_at=NOW + timedelta(seconds=240),
        revocations_digest=governance_revocations_digest(tuple(revocations)),
        signatures=(
            ApprovalSignature("principal:root", "root-key", b"0" * 64),
            ApprovalSignature("principal:root-two", "root-two-key", b"0" * 64),
        ),
    )
    message = snapshot.signing_bytes()
    return replace(snapshot, signatures=(
        ApprovalSignature("principal:root", "root-key", verifier.sign(b"R" * 32, message)),
        ApprovalSignature("principal:root-two", "root-two-key", verifier.sign(b"S" * 32, message)),
    ))


def signed_revocation(target_ref, reason_ref):
    verifier = TestOnlySignatureVerifier()
    revocation = GovernanceRevocation(
        target_ref=target_ref,
        revoked_at=NOW,
        reason_ref=reason_ref,
        signatures=(
            ApprovalSignature("principal:root", "root-key", b"0" * 64),
            ApprovalSignature("principal:root-two", "root-two-key", b"0" * 64),
        ),
    )
    message = revocation.signing_bytes()
    return replace(revocation, signatures=(
        ApprovalSignature("principal:root", "root-key", verifier.sign(b"R" * 32, message)),
        ApprovalSignature("principal:root-two", "root-two-key", verifier.sign(b"S" * 32, message)),
    ))


def governance_bundle(rule, revocations=()):
    verifier = TestOnlySignatureVerifier()
    keys = (
        TrustedGovernanceKey("root-key", "principal:root", "root", b"R" * 32),
        TrustedGovernanceKey("root-two-key", "principal:root-two", "root", b"S" * 32),
        TrustedGovernanceKey("approver-a-key", "principal:a", "approver", b"A" * 32),
        TrustedGovernanceKey("approver-b-key", "principal:b", "approver", b"B" * 32),
    )
    resolver = HSIANGovernanceResolver(keys, verifier, expected_entity_ref="entity:hsian:collective", minimum_root_signatures=2)
    mandate = AuthorityMandate(
        authority_ref=rule.authority_ref,
        entity_ref="entity:hsian:collective",
        scopes=tuple(sorted({"response_rule:approve", *rule.required_scopes})),
        eligible_approvers=("principal:a", "principal:b"),
        minimum_approvals=2,
        issued_at=NOW - timedelta(days=1),
        expires_at=NOW + timedelta(days=30),
        root_signatures=(
            ApprovalSignature("principal:root", "root-key", b"0" * 64),
            ApprovalSignature("principal:root-two", "root-two-key", b"0" * 64),
        ),
    )
    message = mandate.signing_bytes()
    mandate = replace(mandate, root_signatures=(
        ApprovalSignature("principal:root", "root-key", verifier.sign(keys[0].public_key, message)),
        ApprovalSignature("principal:root-two", "root-two-key", verifier.sign(keys[1].public_key, message)),
    ))
    decision = ApprovalDecision(
        decision_ref=rule.approval_ref,
        authority_ref=rule.authority_ref,
        rule_digest=response_rule_digest(rule),
        status="approved",
        issued_at=NOW - timedelta(minutes=5),
        expires_at=NOW + timedelta(days=2),
        evidence_refs=("evidence:hsian:policy:1",),
        signatures=(
            ApprovalSignature("principal:a", "approver-a-key", b"0" * 64),
            ApprovalSignature("principal:b", "approver-b-key", b"0" * 64),
        ),
    )
    message = decision.signing_bytes()
    decision = replace(decision, signatures=(
        ApprovalSignature("principal:a", "approver-a-key", verifier.sign(keys[2].public_key, message)),
        ApprovalSignature("principal:b", "approver-b-key", verifier.sign(keys[3].public_key, message)),
    ))
    return (
        resolver,
        (mandate,),
        (decision,),
        signed_status_snapshot(revocations),
        verifier,
        keys,
    )


class RepresentativeRegistryTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteKnowledgeStore()
        self.registry = SQLiteResponseRuleRegistry(self.store)

    def tearDown(self):
        self.store.close()

    def register(self, item=None):
        selected = item or make_rule()
        resolver, mandates, decisions, snapshot, verifier, keys = governance_bundle(selected)
        overlaps = self.registry.register(
            selected,
            recorded_at=NOW,
            actor_ref="process:governance-registry",
            governance_resolver=resolver,
            authority_mandates=mandates,
            approval_decisions=decisions,
            status_snapshot=snapshot,
        )
        return overlaps, resolver, snapshot, verifier, keys

    def test_register_requires_cryptographically_verified_collective_evidence(self):
        item = make_rule()
        resolver, mandates, decisions, snapshot, _, _ = governance_bundle(item)
        with self.assertRaises(RuleRegistryError):
            self.registry.register(
                item,
                recorded_at=NOW,
                actor_ref="process:governance-registry",
                governance_resolver=resolver,
                authority_mandates=(),
                approval_decisions=decisions,
                status_snapshot=snapshot,
            )
        self.assertEqual(self.registry.active_rules(), ())

    def test_registration_persists_and_records_verified_approvers(self):
        self.assertEqual(self.register()[0], ())
        active = self.registry.active_rules()
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0].response_text, "Hello.")
        events = self.registry.events("rule-one")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "registered")
        self.assertEqual(events[0]["actor_ref"], "process:governance-registry")
        self.assertEqual(events[0]["decision_ref"], "decision-one")
        self.assertIn("principal:a", events[0]["detail"])
        self.assertIn("principal:b", events[0]["detail"])
        self.assertIn("evidence:hsian:policy:1", events[0]["detail"])

    def test_duplicate_rule_id_cannot_be_replaced(self):
        self.register()
        changed = make_rule(answer="Changed answer.")
        resolver, mandates, decisions, snapshot, _, _ = governance_bundle(changed)
        with self.assertRaises(RuleRegistryError):
            self.registry.register(
                changed,
                recorded_at=NOW,
                actor_ref="process:governance-registry",
                governance_resolver=resolver,
                authority_mandates=mandates,
                approval_decisions=decisions,
                status_snapshot=snapshot,
            )

    def test_overlapping_triggers_are_reported_not_silently_resolved(self):
        self.register()
        overlaps, _, _, _, _ = self.register(
            make_rule("rule-two", answer="Different answer.", approval="decision-two")
        )
        self.assertEqual(overlaps, ("rule-one",))
        self.assertEqual(len(self.registry.active_rules()), 2)

    def test_revocation_requires_a_valid_root_signature_and_removes_active_rule(self):
        _, resolver, _, _, _ = self.register()
        revocation = signed_revocation("rule-one", "decision:revoke:one")
        snapshot = signed_status_snapshot((revocation,))
        self.registry.revoke(
            "rule-one",
            recorded_at=NOW,
            actor_ref="process:governance-registry",
            governance_resolver=resolver,
            revocation=revocation,
            status_snapshot=snapshot,
            revocations=(revocation,),
        )
        self.assertEqual(self.registry.status("rule-one"), "revoked")
        self.assertEqual(self.registry.active_rules(), ())
        self.assertEqual(
            [event["event_type"] for event in self.registry.events("rule-one")],
            ["registered", "revoked"],
        )

    def test_forged_revocation_cannot_change_registry_state(self):
        _, resolver, _, _, _ = self.register()
        revocation = signed_revocation("rule-one", "decision:revoke:forged")
        invalid = replace(revocation, signatures=(
            ApprovalSignature("principal:root", "root-key", b"X" * 64),
            revocation.signatures[1],
        ))
        snapshot = signed_status_snapshot((invalid,))
        with self.assertRaises(PermissionError):
            self.registry.revoke(
                "rule-one",
                recorded_at=NOW,
                actor_ref="process:governance-registry",
                governance_resolver=resolver,
                revocation=invalid,
                status_snapshot=snapshot,
                revocations=(invalid,),
            )
        self.assertEqual(self.registry.status("rule-one"), "active")

    def test_revocation_must_target_the_rule_or_its_decision(self):
        _, resolver, _, _, _ = self.register()
        wrong = signed_revocation("another-rule", "decision:revoke:wrong")
        snapshot = signed_status_snapshot((wrong,))
        with self.assertRaises(RuleRegistryError):
            self.registry.revoke(
                "rule-one",
                recorded_at=NOW,
                actor_ref="process:governance-registry",
                governance_resolver=resolver,
                revocation=wrong,
                status_snapshot=snapshot,
                revocations=(wrong,),
            )
        self.assertEqual(self.registry.status("rule-one"), "active")

    def test_supersession_requires_a_signed_root_revocation_and_approved_replacement(self):
        self.register()
        self.register(make_rule("rule-two", "hello again", "Hello again.", "decision-two"))
        resolver, _, _, _, _, _ = governance_bundle(make_rule())
        revocation = signed_revocation("rule-one", "decision:supersede:one")
        snapshot = signed_status_snapshot((revocation,))
        self.registry.supersede(
            "rule-one",
            "rule-two",
            recorded_at=NOW,
            actor_ref="process:governance-registry",
            governance_resolver=resolver,
            revocation=revocation,
            status_snapshot=snapshot,
            revocations=(revocation,),
        )
        self.assertEqual(self.registry.status("rule-one"), "superseded")
        self.assertEqual(self.registry.status("rule-two"), "active")
        self.assertEqual(tuple(rule.rule_id for rule in self.registry.active_rules()), ("rule-two",))
        self.assertEqual(self.registry.events("rule-one")[-1]["event_type"], "superseded")

    def test_only_active_rule_can_be_revoked_or_superseded(self):
        _, resolver, _, _, _ = self.register()
        revocation = signed_revocation("missing", "decision:revoke:missing")
        snapshot = signed_status_snapshot((revocation,))
        with self.assertRaises(RuleRegistryError):
            self.registry.revoke(
                "missing",
                recorded_at=NOW,
                actor_ref="process:governance-registry",
                governance_resolver=resolver,
                revocation=revocation,
                status_snapshot=snapshot,
                revocations=(revocation,),
            )

    def test_audit_events_reject_updates_and_deletes(self):
        self.register()
        with self.assertRaises(sqlite3.IntegrityError):
            self.store._db.execute(
                "UPDATE response_rule_events SET detail='tampered' WHERE rule_id='rule-one'"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.store._db.execute(
                "DELETE FROM response_rule_events WHERE rule_id='rule-one'"
            )


if __name__ == "__main__":
    unittest.main()
