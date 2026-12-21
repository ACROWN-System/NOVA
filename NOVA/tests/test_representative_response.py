from datetime import datetime, timedelta, timezone
import unittest

from NOVA.knowledge_intelligence.representative import (
    ResponseRule,
    select_response,
)


NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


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


class RepresentativeResponseTests(unittest.TestCase):
    def test_exact_approved_match_returns_authored_text_unchanged(self):
        decision = select_response(
            "  HOW do I contact   support? ",
            [rule()],
            granted_scopes={"owner:private"},
            authorised_authority_refs={"hsian:collective-policy:7"},
            approved_decision_refs={"decision:approved:42"},
            now=NOW,
        )
        self.assertEqual(decision.outcome, "matched")
        self.assertEqual(decision.response_text, "Please use the support channel.")
        self.assertEqual(decision.rule_ids, ("rule-hello",))
        self.assertEqual(decision.authority_refs, ("hsian:collective-policy:7",))
        self.assertEqual(decision.approval_refs, ("decision:approved:42",))

    def test_unrecognised_authority_reference_escalates(self):
        decision = select_response(
            "How do I contact support?",
            [rule()],
            granted_scopes={"owner:private"},
            authorised_authority_refs={"hsian:unrecognised:999"},
            approved_decision_refs={"decision:approved:42"},
            now=NOW,
        )
        self.assertEqual(decision.outcome, "escalate")
        self.assertIsNone(decision.response_text)

    def test_unrecognised_approval_reference_escalates(self):
        decision = select_response(
            "How do I contact support?",
            [rule()],
            granted_scopes={"owner:private"},
            authorised_authority_refs={"hsian:collective-policy:7"},
            approved_decision_refs=set(),
            now=NOW,
        )
        self.assertEqual(decision.outcome, "escalate")

    def test_reference_inputs_reject_plain_string(self):
        with self.assertRaises(ValueError):
            select_response(
                "How do I contact support?",
                [rule()],
                granted_scopes={"owner:private"},
                authorised_authority_refs="hsian:collective-policy:7",
                approved_decision_refs={"decision:approved:42"},
                now=NOW,
            )

    def test_non_exact_query_escalates_instead_of_guessing(self):
        decision = select_response(
            "Where can I get help?",
            [rule()],
            granted_scopes={"owner:private"},
            authorised_authority_refs={"hsian:collective-policy:7"},
            approved_decision_refs={"decision:approved:42"},
            now=NOW,
        )
        self.assertEqual(decision.outcome, "escalate")
        self.assertIsNone(decision.response_text)

    def test_missing_scope_hides_private_rule(self):
        decision = select_response(
            "How do I contact support?",
            [rule()],
            granted_scopes=set(),
            authorised_authority_refs={"hsian:collective-policy:7"},
            approved_decision_refs={"decision:approved:42"},
            now=NOW,
        )
        self.assertEqual(decision.outcome, "escalate")

    def test_expired_rule_is_not_used(self):
        decision = select_response(
            "How do I contact support?",
            [rule(expires_at=NOW)],
            granted_scopes={"owner:private"},
            authorised_authority_refs={"hsian:collective-policy:7"},
            approved_decision_refs={"decision:approved:42"},
            now=NOW,
        )
        self.assertEqual(decision.outcome, "escalate")

    def test_future_rule_is_not_used(self):
        decision = select_response(
            "How do I contact support?",
            [rule(effective_at=NOW + timedelta(seconds=1))],
            granted_scopes={"owner:private"},
            authorised_authority_refs={"hsian:collective-policy:7"},
            approved_decision_refs={"decision:approved:42"},
            now=NOW,
        )
        self.assertEqual(decision.outcome, "escalate")

    def test_conflicting_rules_escalate(self):
        decision = select_response(
            "How do I contact support?",
            [
                rule(),
                rule(rule_id="rule-other", response_text="Please email the team."),
            ],
            granted_scopes={"owner:private"},
            authorised_authority_refs={"hsian:collective-policy:7"},
            approved_decision_refs={"decision:approved:42"},
            now=NOW,
        )
        self.assertEqual(decision.outcome, "escalate")
        self.assertEqual(decision.rule_ids, ("rule-hello", "rule-other"))
        self.assertIn("Conflicting", decision.reason)

    def test_same_answer_from_multiple_rules_is_deterministic(self):
        decision = select_response(
            "How do I contact support?",
            [rule(), rule(rule_id="rule-second")],
            granted_scopes={"owner:private"},
            authorised_authority_refs={"hsian:collective-policy:7"},
            approved_decision_refs={"decision:approved:42"},
            now=NOW,
        )
        self.assertEqual(decision.outcome, "matched")
        self.assertEqual(decision.rule_ids, ("rule-hello", "rule-second"))

    def test_unapproved_rule_cannot_be_constructed(self):
        with self.assertRaises(ValueError):
            rule(status="proposal")

    def test_naive_clock_is_rejected(self):
        with self.assertRaises(ValueError):
            select_response(
                "How do I contact support?",
                [rule()],
                granted_scopes={"owner:private"},
                authorised_authority_refs={"hsian:collective-policy:7"},
                approved_decision_refs={"decision:approved:42"},
                now=datetime(2026, 12, 21, 12, 0),
            )

    def test_invalid_expiry_window_is_rejected(self):
        with self.assertRaises(ValueError):
            rule(
                effective_at=NOW,
                expires_at=NOW - timedelta(seconds=1),
            )


if __name__ == "__main__":
    unittest.main()
