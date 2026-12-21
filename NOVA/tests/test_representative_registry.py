from datetime import datetime, timezone
import unittest

from NOVA.knowledge_intelligence.local_store import SQLiteKnowledgeStore
from NOVA.knowledge_intelligence.representative import ResponseRule
from NOVA.knowledge_intelligence.representative_registry import (
    RuleRegistryError,
    SQLiteResponseRuleRegistry,
)


NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


def make_rule(rule_id="rule-one", phrase="hello", answer="Hello."):
    return ResponseRule(
        rule_id=rule_id,
        trigger_phrases=(phrase,),
        response_text=answer,
        authority_ref="hsian:policy:1",
        approval_ref="decision:approved:1",
    )


class RepresentativeRegistryTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteKnowledgeStore()
        self.registry = SQLiteResponseRuleRegistry(self.store)

    def tearDown(self):
        self.store.close()

    def register(self, rule=None):
        return self.registry.register(
            rule or make_rule(),
            recorded_at=NOW,
            actor_ref="actor:governance-process:1",
            verified_authority_refs={"hsian:policy:1"},
            verified_decision_refs={"decision:approved:1"},
        )

    def test_register_requires_verified_authority_and_decision(self):
        with self.assertRaises(RuleRegistryError):
            self.registry.register(
                make_rule(),
                recorded_at=NOW,
                actor_ref="actor:governance-process:1",
                verified_authority_refs=set(),
                verified_decision_refs={"decision:approved:1"},
            )
        self.assertEqual(self.registry.active_rules(), ())

    def test_registration_persists_and_records_provenance(self):
        self.assertEqual(self.register(), ())
        active = self.registry.active_rules()
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0].response_text, "Hello.")
        events = self.registry.events("rule-one")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "registered")
        self.assertEqual(events[0]["actor_ref"], "actor:governance-process:1")
        self.assertEqual(events[0]["decision_ref"], "decision:approved:1")

    def test_duplicate_rule_id_cannot_be_replaced(self):
        self.register()
        with self.assertRaises(RuleRegistryError):
            self.register(make_rule(answer="Changed answer."))

    def test_overlapping_triggers_are_reported_not_silently_resolved(self):
        self.register()
        overlaps = self.register(make_rule("rule-two", answer="Different answer."))
        self.assertEqual(overlaps, ("rule-one",))
        self.assertEqual(len(self.registry.active_rules()), 2)

    def test_revoked_rule_is_not_returned_as_active(self):
        self.register()
        self.registry.revoke(
            "rule-one",
            recorded_at=NOW,
            actor_ref="actor:governance-process:1",
            decision_ref="decision:revoke:1",
        )
        self.assertEqual(self.registry.status("rule-one"), "revoked")
        self.assertEqual(self.registry.active_rules(), ())
        self.assertEqual(
            [event["event_type"] for event in self.registry.events("rule-one")],
            ["registered", "revoked"],
        )

    def test_only_active_rule_can_be_revoked(self):
        with self.assertRaises(RuleRegistryError):
            self.registry.revoke(
                "missing",
                recorded_at=NOW,
                actor_ref="actor:governance-process:1",
                decision_ref="decision:revoke:1",
            )

    def test_supersession_preserves_old_record_and_activates_replacement(self):
        self.register()
        self.register(make_rule("rule-two", "hello again", "Hello again."))
        self.registry.supersede(
            "rule-one",
            "rule-two",
            recorded_at=NOW,
            actor_ref="actor:governance-process:1",
            decision_ref="decision:supersede:1",
        )
        self.assertEqual(self.registry.status("rule-one"), "superseded")
        self.assertEqual(self.registry.status("rule-two"), "active")
        self.assertEqual(tuple(rule.rule_id for rule in self.registry.active_rules()), ("rule-two",))
        self.assertEqual(self.registry.events("rule-one")[-1]["event_type"], "superseded")

    def test_supersession_requires_existing_active_replacement(self):
        self.register()
        with self.assertRaises(RuleRegistryError):
            self.registry.supersede(
                "rule-one",
                "missing",
                recorded_at=NOW,
                actor_ref="actor:governance-process:1",
                decision_ref="decision:supersede:1",
            )
        self.assertEqual(self.registry.status("rule-one"), "active")


if __name__ == "__main__":
    unittest.main()
