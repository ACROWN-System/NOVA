from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import unittest
from dataclasses import replace

from NOVA.knowledge_intelligence.governance import (
    ApprovalDecision,
    ApprovalSignature,
    AuthorityMandate,
    GovernanceStatusSnapshot,
    HSIANGovernanceResolver,
    TrustedGovernanceKey,
    governance_revocations_digest,
    response_rule_digest,
)
from NOVA.knowledge_intelligence.representative import (
    ResponseRule,
    select_response,
)


NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class TestOnlySignatureVerifier:
    """Test-only signature double. Never use for real governance evidence."""

    @staticmethod
    def sign(public_key, message):
        return hashlib.sha512(public_key + message).digest()

    def verify(self, public_key, message, signature):
        return hmac.compare_digest(self.sign(public_key, message), signature)


def rule(**overrides):
    values = {
        "rule_id": "rule-hello",
        "trigger_phrases": ("How do I contact support?",),
        "response_text": "Please use the support channel.",
        "authority_ref": "hsian:collective-policy:7",
        "approval_ref": "decision:approved:42",
    }
    values.update(overrides)
    return ResponseRule(**values)


def governance_for(rules, *, minimum_approvals=2, revocations=()):
    verifier = TestOnlySignatureVerifier()
    keys = (
        TrustedGovernanceKey("root-key", "principal:root", "root", b"R" * 32),
        TrustedGovernanceKey("root-two-key", "principal:root-two", "root", b"S" * 32),
        TrustedGovernanceKey("approver-a-key", "principal:a", "approver", b"A" * 32),
        TrustedGovernanceKey("approver-b-key", "principal:b", "approver", b"B" * 32),
        TrustedGovernanceKey("approver-c-key", "principal:c", "approver", b"C" * 32),
    )
    resolver = HSIANGovernanceResolver(keys, verifier, expected_entity_ref="entity:hsian:collective", minimum_root_signatures=2)
    first = rules[0]
    mandate = AuthorityMandate(
        authority_ref=first.authority_ref,
        entity_ref="entity:hsian:collective",
        scopes=tuple(sorted({"response_rule:approve", *{
            scope for candidate in rules for scope in candidate.required_scopes
        }})),
        eligible_approvers=("principal:a", "principal:b", "principal:c"),
        minimum_approvals=minimum_approvals,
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
    decisions = []
    for index, item in enumerate(rules):
        decision = ApprovalDecision(
            decision_ref=item.approval_ref,
            authority_ref=item.authority_ref,
            rule_digest=response_rule_digest(item),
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
        decision = replace(
            decision,
            signatures=(
                ApprovalSignature("principal:a", "approver-a-key",
                                  verifier.sign(keys[2].public_key, message)),
                ApprovalSignature("principal:b", "approver-b-key",
                                  verifier.sign(keys[3].public_key, message)),
            ),
        )
        decisions.append(decision)
    revocation_records = tuple(revocations)
    snapshot = GovernanceStatusSnapshot(
        snapshot_ref="snapshot:governance:response",
        issued_at=NOW - timedelta(seconds=60),
        expires_at=NOW + timedelta(seconds=240),
        revocations_digest=governance_revocations_digest(revocation_records),
        signatures=(
            ApprovalSignature("principal:root", "root-key", b"0" * 64),
            ApprovalSignature("principal:root-two", "root-two-key", b"0" * 64),
        ),
    )
    snapshot_message = snapshot.signing_bytes()
    snapshot = replace(snapshot, signatures=(
        ApprovalSignature("principal:root", "root-key", verifier.sign(keys[0].public_key, snapshot_message)),
        ApprovalSignature("principal:root-two", "root-two-key", verifier.sign(keys[1].public_key, snapshot_message)),
    ))
    return resolver, (mandate,), tuple(decisions), snapshot


def choose(query, rules, *, granted_scopes=None, now=NOW, minimum_approvals=2, revocations=()):
    resolver, mandates, decisions, snapshot = governance_for(
        rules, minimum_approvals=minimum_approvals, revocations=revocations
    )
    return select_response(
        query,
        rules,
        granted_scopes=granted_scopes if granted_scopes is not None else {"owner:private"},
        governance_resolver=resolver,
        authority_mandates=mandates,
        approval_decisions=decisions,
        status_snapshot=snapshot,
        revocations=revocations,
        now=now,
    )


class RepresentativeResponseTests(unittest.TestCase):
    def test_exact_approved_match_returns_authored_text_unchanged(self):
        decision = choose("  HOW do I contact   support? ", [rule()])
        self.assertEqual(decision.outcome, "matched")
        self.assertEqual(decision.response_text, "Please use the support channel.")
        self.assertEqual(decision.rule_ids, ("rule-hello",))
        self.assertEqual(decision.authority_refs, ("hsian:collective-policy:7",))
        self.assertEqual(decision.approval_refs, ("decision:approved:42",))

    def test_non_exact_query_escalates_instead_of_guessing(self):
        decision = choose("Where can I get help?", [rule()])
        self.assertEqual(decision.outcome, "escalate")
        self.assertIsNone(decision.response_text)

    def test_missing_scope_hides_private_rule(self):
        decision = choose("How do I contact support?", [rule()], granted_scopes=set())
        self.assertEqual(decision.outcome, "escalate")

    def test_expired_rule_is_not_used(self):
        decision = choose(
            "How do I contact support?",
            [rule(expires_at=NOW)],
        )
        self.assertEqual(decision.outcome, "escalate")

    def test_future_rule_is_not_used(self):
        decision = choose(
            "How do I contact support?",
            [rule(effective_at=NOW + timedelta(seconds=1))],
        )
        self.assertEqual(decision.outcome, "escalate")

    def test_conflicting_rules_escalate(self):
        rules = [
            rule(),
            rule(rule_id="rule-other", approval_ref="decision:approved:43",
                 response_text="Please email the team."),
        ]
        decision = choose("How do I contact support?", rules)
        self.assertEqual(decision.outcome, "escalate")
        self.assertEqual(decision.rule_ids, ("rule-hello", "rule-other"))
        self.assertIn("Conflicting", decision.reason)

    def test_same_answer_from_multiple_rules_is_deterministic(self):
        rules = [
            rule(),
            rule(rule_id="rule-second", approval_ref="decision:approved:43"),
        ]
        decision = choose("How do I contact support?", rules)
        self.assertEqual(decision.outcome, "matched")
        self.assertEqual(decision.rule_ids, ("rule-hello", "rule-second"))

    def test_decision_must_be_bound_to_exact_response_text(self):
        original = rule()
        resolver, mandates, decisions, snapshot = governance_for([original])
        changed = rule(response_text="Changed after collective approval.")
        decision = select_response(
            "How do I contact support?",
            [changed],
            granted_scopes={"owner:private"},
            governance_resolver=resolver,
            authority_mandates=mandates,
            approval_decisions=decisions,
            status_snapshot=snapshot,
            now=NOW,
        )
        self.assertEqual(decision.outcome, "escalate")

    def test_one_approver_cannot_meet_collective_minimum(self):
        decision = choose(
            "How do I contact support?",
            [rule()],
            minimum_approvals=3,
        )
        self.assertEqual(decision.outcome, "escalate")

    def test_naive_clock_is_rejected(self):
        resolver, mandates, decisions, snapshot = governance_for([rule()])
        with self.assertRaises(ValueError):
            select_response(
                "How do I contact support?",
                [rule()],
                granted_scopes={"owner:private"},
                governance_resolver=resolver,
                authority_mandates=mandates,
                approval_decisions=decisions,
                status_snapshot=snapshot,
                now=datetime(2026, 12, 21, 12, 0),
            )

    def test_caller_supplied_reference_sets_are_not_accepted(self):
        with self.assertRaises(TypeError):
            select_response(
                "How do I contact support?",
                [rule()],
                granted_scopes={"owner:private"},
                authorised_authority_refs={"hsian:collective-policy:7"},
                approved_decision_refs={"decision:approved:42"},
                now=NOW,
            )

    def test_invalid_expiry_window_is_rejected(self):
        with self.assertRaises(ValueError):
            rule(effective_at=NOW, expires_at=NOW - timedelta(seconds=1))


if __name__ == "__main__":
    unittest.main()
