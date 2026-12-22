from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import unittest
from dataclasses import replace

from NOVA.knowledge_intelligence.connectors import (
    CapabilitySpec,
    ConnectorAuthorization,
    ConnectorManifest,
)
from NOVA.knowledge_intelligence.records import AccessContext
from NOVA.knowledge_intelligence.response_dispatch import (
    ResponseDispatchContext,
    evaluate_response_dispatch,
)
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
    first = rules[0]
    entity_ref = first.represented_entity_ref or "entity:hsian:collective"
    resolver = HSIANGovernanceResolver(keys, verifier, expected_entity_ref=entity_ref, minimum_root_signatures=2)
    mandate = AuthorityMandate(
        authority_ref=first.authority_ref,
        entity_ref=entity_ref,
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




class ResponseDispatchTests(unittest.TestCase):
    ORGAN = "organ:imperial-slack-mouth"
    ENTITY = "entity:emperor-hsian"
    RESOURCE = "channel:imperial-public-introductions"
    ORGAN_SCOPE = f"organ:{ORGAN}:public:reply"

    def dispatch_rule(self, risk_class="routine"):
        return rule(
            rule_id="rule-dispatch",
            trigger_phrases=("hello",),
            response_text="Hello. How can we help?",
            approval_ref="decision:dispatch",
            risk_class=risk_class,
            organ_ref=self.ORGAN,
            represented_entity_ref=self.ENTITY,
            allowed_audiences=("public",),
            allowed_platforms=("slack",),
            allowed_resource_refs=(self.RESOURCE,),
            allowed_operations=("reply",),
            allowed_capabilities=("messages.publish",),
            required_scopes=("owner:private", self.ORGAN_SCOPE),
        )

    def context(self, **overrides):
        values = {
            "message_ref": "slack:message:123",
            "organ_ref": self.ORGAN,
            "represented_entity_ref": self.ENTITY,
            "audience": "public",
            "platform_id": "slack",
            "resource_ref": self.RESOURCE,
            "operation": "reply",
            "capability": "messages.publish",
        }
        values.update(overrides)
        return ResponseDispatchContext(**values)

    def connector(self, *, scopes=("chat:write",), resources=None):
        manifest = ConnectorManifest(
            platform_id="slack",
            version="1.0.0",
            capabilities=(
                CapabilitySpec("messages.publish", "write", ("chat:write",), True),
            ),
        )
        authorization = ConnectorAuthorization(
            platform_id="slack",
            account_ref="account:imperial-slack",
            provider_scopes=frozenset(scopes),
            enabled_capabilities=frozenset({"messages.publish"}),
            resource_refs=frozenset(resources or {self.RESOURCE}),
        )
        access = AccessContext(frozenset({"owner:private", self.ORGAN_SCOPE}))
        return manifest, authorization, access

    def evaluate(self, selected_rule, *, context=None, scopes=None, connector=None):
        resolver, mandates, decisions, snapshot = governance_for([selected_rule])
        manifest, authorization, entity_access = connector or self.connector()
        return evaluate_response_dispatch(
            "hello",
            [selected_rule],
            granted_scopes=scopes if scopes is not None else {"owner:private", self.ORGAN_SCOPE},
            governance_resolver=resolver,
            authority_mandates=mandates,
            approval_decisions=decisions,
            status_snapshot=snapshot,
            now=NOW,
            context=context or self.context(),
            connector_manifest=manifest,
            connector_authorization=authorization,
            entity_access=entity_access,
        )

    def test_low_risk_preapproved_reply_is_auto_send_eligible_without_per_message_confirmation(self):
        result = self.evaluate(self.dispatch_rule("routine"))
        self.assertEqual(result.outcome, "auto_send_eligible")
        self.assertEqual(result.response_text, "Hello. How can we help?")
        self.assertEqual(result.message_ref, "slack:message:123")
        self.assertIn("decision:dispatch", result.approval_refs)
        self.assertIn("evidence:hsian:policy:1", result.evidence_refs)
        self.assertIn("standing policy", result.reason)

    def test_bounded_information_reply_requires_signed_evidence_and_can_be_eligible(self):
        result = self.evaluate(self.dispatch_rule("bounded_information"))
        self.assertEqual(result.outcome, "auto_send_eligible")
        self.assertTrue(result.evidence_refs)

    def test_review_sensitive_and_high_impact_rules_are_drafts_not_automatic_replies(self):
        for risk in ("review_required", "sensitive", "high_impact"):
            with self.subTest(risk=risk):
                result = self.evaluate(self.dispatch_rule(risk))
                self.assertEqual(result.outcome, "draft")
                self.assertEqual(result.response_text, "Hello. How can we help?")
                self.assertIn("no message was sent", result.reason)

    def test_legacy_rule_without_explicit_organ_binding_cannot_be_auto_dispatched(self):
        result = self.evaluate(rule())
        self.assertEqual(result.outcome, "escalate")
        self.assertIsNone(result.response_text)

    def test_rule_cannot_cross_from_public_to_imperial_audience(self):
        result = self.evaluate(self.dispatch_rule(), context=self.context(audience="imperial"))
        self.assertEqual(result.outcome, "escalate")
        self.assertIn("audience", result.reason)

    def test_rule_cannot_be_used_by_another_imperial_organ(self):
        result = self.evaluate(self.dispatch_rule(), context=self.context(organ_ref="organ:other"))
        self.assertEqual(result.outcome, "escalate")
        self.assertIn("organ", result.reason)

    def test_rule_cannot_be_used_for_an_unlisted_channel(self):
        result = self.evaluate(
            self.dispatch_rule(),
            context=self.context(resource_ref="channel:other"),
        )
        self.assertEqual(result.outcome, "escalate")
        self.assertIn("destination", result.reason)

    def test_missing_provider_write_scope_prevents_automatic_dispatch(self):
        connector = self.connector(scopes=())
        result = self.evaluate(self.dispatch_rule(), connector=connector)
        self.assertEqual(result.outcome, "escalate")
        self.assertIn("authorization denied", result.reason)

    def test_rule_required_organ_scope_must_be_in_the_root_signed_mandate(self):
        selected = self.dispatch_rule()
        resolver, mandates, decisions, snapshot = governance_for([selected])
        narrowed = replace(mandates[0], scopes=("response_rule:approve", "owner:private"))
        # The existing signatures no longer cover the modified mandate; resolution fails closed.
        result = evaluate_response_dispatch(
            "hello",
            [selected],
            granted_scopes={"owner:private", self.ORGAN_SCOPE},
            governance_resolver=resolver,
            authority_mandates=(narrowed,),
            approval_decisions=decisions,
            status_snapshot=snapshot,
            now=NOW,
            context=self.context(),
            connector_manifest=self.connector()[0],
            connector_authorization=self.connector()[1],
            entity_access=self.connector()[2],
        )
        self.assertEqual(result.outcome, "escalate")


if __name__ == "__main__":
    unittest.main()
