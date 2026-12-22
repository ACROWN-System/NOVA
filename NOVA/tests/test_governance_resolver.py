import hashlib
import hmac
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
from NOVA.knowledge_intelligence.representative import ResponseRule


NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class TestOnlySignatureVerifier:
    """Deterministic test double; not cryptography and never for production."""

    @staticmethod
    def sign(public_key, message):
        return hashlib.sha512(public_key + message).digest()

    def verify(self, public_key, message, signature):
        return hmac.compare_digest(self.sign(public_key, message), signature)


def make_rule(**changes):
    values = {
        "rule_id": "rule:hello",
        "trigger_phrases": ("hello",),
        "response_text": "Hello from the approved collective response.",
        "authority_ref": "authority:hsian:responses:v1",
        "approval_ref": "decision:response:hello:v1",
    }
    values.update(changes)
    return ResponseRule(**values)


class GovernanceResolverTests(unittest.TestCase):
    def setUp(self):
        self.verifier = TestOnlySignatureVerifier()
        self.keys = (
            TrustedGovernanceKey("key:root", "principal:root", "root", b"R" * 32),
            TrustedGovernanceKey("key:root-two", "principal:root-two", "root", b"S" * 32),
            TrustedGovernanceKey("key:a", "principal:a", "approver", b"A" * 32),
            TrustedGovernanceKey("key:b", "principal:b", "approver", b"B" * 32),
            TrustedGovernanceKey("key:c", "principal:c", "approver", b"C" * 32),
        )
        self.resolver = HSIANGovernanceResolver(self.keys, self.verifier, expected_entity_ref="entity:hsian:collective", minimum_root_signatures=2)
        self.rule = make_rule()
        mandate = AuthorityMandate(
            authority_ref=self.rule.authority_ref,
            entity_ref="entity:hsian:collective",
            scopes=tuple(sorted({"response_rule:approve", *self.rule.required_scopes})),
            eligible_approvers=("principal:a", "principal:b", "principal:c"),
            minimum_approvals=2,
            issued_at=NOW - timedelta(hours=1),
            expires_at=NOW + timedelta(days=10),
            root_signatures=(
                ApprovalSignature("principal:root", "key:root", b"0" * 64),
                ApprovalSignature("principal:root-two", "key:root-two", b"0" * 64),
            ),
        )
        message = mandate.signing_bytes()
        self.mandate = replace(mandate, root_signatures=(
            ApprovalSignature("principal:root", "key:root",
                              self.verifier.sign(self.keys[0].public_key, message)),
            ApprovalSignature("principal:root-two", "key:root-two",
                              self.verifier.sign(self.keys[1].public_key, message)),
        ))
        decision = ApprovalDecision(
            decision_ref=self.rule.approval_ref,
            authority_ref=self.rule.authority_ref,
            rule_digest=response_rule_digest(self.rule),
            status="approved",
            issued_at=NOW - timedelta(minutes=5),
            expires_at=NOW + timedelta(days=2),
            evidence_refs=("evidence:hsian:response-policy:1",),
            signatures=(
                ApprovalSignature("principal:a", "key:a", b"0" * 64),
                ApprovalSignature("principal:b", "key:b", b"0" * 64),
            ),
        )
        message = decision.signing_bytes()
        self.decision = replace(
            decision,
            signatures=(
                ApprovalSignature("principal:a", "key:a",
                                  self.verifier.sign(self.keys[2].public_key, message)),
                ApprovalSignature("principal:b", "key:b",
                                  self.verifier.sign(self.keys[3].public_key, message)),
            ),
        )

    def make_snapshot(self, revocations=()):
        snapshot = GovernanceStatusSnapshot(
            snapshot_ref="snapshot:governance:1",
            issued_at=NOW - timedelta(seconds=60),
            expires_at=NOW + timedelta(seconds=240),
            revocations_digest=governance_revocations_digest(revocations),
            signatures=(
                ApprovalSignature("principal:root", "key:root", b"0" * 64),
                ApprovalSignature("principal:root-two", "key:root-two", b"0" * 64),
            ),
        )
        message = snapshot.signing_bytes()
        return replace(snapshot, signatures=(
            ApprovalSignature("principal:root", "key:root",
                              self.verifier.sign(self.keys[0].public_key, message)),
            ApprovalSignature("principal:root-two", "key:root-two",
                              self.verifier.sign(self.keys[1].public_key, message)),
        ))

    def resolve(self, **overrides):
        args = {
            "rule": self.rule,
            "mandates": (self.mandate,),
            "decisions": (self.decision,),
            "status_snapshot": self.make_snapshot(),
            "revocations": (),
            "now": NOW,
        }
        args.update(overrides)
        return self.resolver.resolve_rule(**args)

    def test_valid_root_mandate_and_two_distinct_approvers_resolve(self):
        result = self.resolve()
        self.assertTrue(result.authorised)
        self.assertEqual(result.authority_ref, self.rule.authority_ref)
        self.assertEqual(result.approval_ref, self.rule.approval_ref)
        self.assertEqual(result.approver_ids, ("principal:a", "principal:b"))
        self.assertIn("response_rule:approve", result.scopes)
        self.assertEqual(result.evidence_refs, ("evidence:hsian:response-policy:1",))

    def test_rule_text_or_trigger_change_invalidates_approval_digest(self):
        changed = make_rule(response_text="A different answer.")
        result = self.resolve(rule=changed)
        self.assertFalse(result.authorised)
        self.assertIn("exact response rule", result.reason)

    def test_invalid_root_signature_fails_closed(self):
        invalid = replace(self.mandate, root_signatures=(
            ApprovalSignature("principal:root", "key:root", b"X" * 64),
            self.mandate.root_signatures[1],
        ))
        result = self.resolve(mandates=(invalid,))
        self.assertFalse(result.authorised)
        self.assertIn("signature is invalid", result.reason)

    def test_invalid_approver_signature_fails_closed(self):
        invalid = replace(
            self.decision,
            signatures=(
                ApprovalSignature("principal:a", "key:a", b"X" * 64),
                self.decision.signatures[1],
            ),
        )
        result = self.resolve(decisions=(invalid,))
        self.assertFalse(result.authorised)
        self.assertIn("signature is invalid", result.reason)

    def test_quorum_must_meet_root_signed_minimum(self):
        mandate = replace(self.mandate, minimum_approvals=3)
        # The test double re-signs the modified mandate as both roots would.
        unsigned = replace(mandate, root_signatures=(
            ApprovalSignature("principal:root", "key:root", b"0" * 64),
            ApprovalSignature("principal:root-two", "key:root-two", b"0" * 64),
        ))
        message = unsigned.signing_bytes()
        mandate = replace(unsigned, root_signatures=(
            ApprovalSignature("principal:root", "key:root",
                              self.verifier.sign(self.keys[0].public_key, message)),
            ApprovalSignature("principal:root-two", "key:root-two",
                              self.verifier.sign(self.keys[1].public_key, message)),
        ))
        result = self.resolve(mandates=(mandate,))
        self.assertFalse(result.authorised)
        self.assertIn("minimum quorum", result.reason)

    def test_ineligible_approver_is_rejected(self):
        mandate = replace(self.mandate, eligible_approvers=("principal:a", "principal:c"))
        unsigned = replace(mandate, root_signatures=(
            ApprovalSignature("principal:root", "key:root", b"0" * 64),
            ApprovalSignature("principal:root-two", "key:root-two", b"0" * 64),
        ))
        message = unsigned.signing_bytes()
        mandate = replace(unsigned, root_signatures=(
            ApprovalSignature("principal:root", "key:root",
                              self.verifier.sign(self.keys[0].public_key, message)),
            ApprovalSignature("principal:root-two", "key:root-two",
                              self.verifier.sign(self.keys[1].public_key, message)),
        ))
        result = self.resolve(mandates=(mandate,))
        self.assertFalse(result.authorised)
        self.assertIn("not an eligible", result.reason)

    def test_signer_key_must_match_the_approver_identity(self):
        invalid = replace(
            self.decision,
            signatures=(
                ApprovalSignature("principal:a", "key:c",
                                  self.verifier.sign(self.keys[4].public_key, self.decision.signing_bytes())),
                self.decision.signatures[1],
            ),
        )
        result = self.resolve(decisions=(invalid,))
        self.assertFalse(result.authorised)
        self.assertIn("does not match", result.reason)

    def test_decision_cannot_outlive_mandate(self):
        invalid = replace(self.decision, expires_at=self.mandate.expires_at + timedelta(seconds=1))
        message = invalid.signing_bytes()
        invalid = replace(
            invalid,
            signatures=tuple(
                ApprovalSignature(x.principal_id, x.key_id,
                                  self.verifier.sign(
                                      self.keys[2 if x.principal_id == "principal:a" else 3].public_key,
                                      message,
                                  ))
                for x in invalid.signatures
            ),
        )
        result = self.resolve(decisions=(invalid,))
        self.assertFalse(result.authorised)
        self.assertIn("validity window", result.reason)

    def test_expired_mandate_fails_closed(self):
        result = self.resolve(now=NOW + timedelta(days=11))
        self.assertFalse(result.authorised)
        self.assertIn("validity window", result.reason)

    def test_decision_must_match_exact_authority_reference(self):
        invalid = replace(self.decision, authority_ref="authority:other")
        message = invalid.signing_bytes()
        invalid = replace(
            invalid,
            signatures=tuple(
                ApprovalSignature(x.principal_id, x.key_id,
                                  self.verifier.sign(
                                      self.keys[2 if x.principal_id == "principal:a" else 3].public_key,
                                      message,
                                  ))
                for x in invalid.signatures
            ),
        )
        result = self.resolve(decisions=(invalid,))
        self.assertFalse(result.authorised)
        self.assertIn("does not belong", result.reason)

    def test_signed_revocation_disables_mandate(self):
        revocation = GovernanceRevocation(
            target_ref=self.mandate.authority_ref,
            revoked_at=NOW - timedelta(minutes=1),
            reason_ref="decision:governance:revoke:1",
            signatures=(
                ApprovalSignature("principal:root", "key:root", b"0" * 64),
                ApprovalSignature("principal:root-two", "key:root-two", b"0" * 64),
            ),
        )
        message = revocation.signing_bytes()
        revocation = replace(
            revocation,
            signatures=(
                ApprovalSignature("principal:root", "key:root",
                                  self.verifier.sign(self.keys[0].public_key, message)),
                ApprovalSignature("principal:root-two", "key:root-two",
                                  self.verifier.sign(self.keys[1].public_key, message)),
            ),
        )
        snapshot = self.make_snapshot((revocation,))
        result = self.resolve(revocations=(revocation,), status_snapshot=snapshot)
        self.assertFalse(result.authorised)
        self.assertIn("revoked", result.reason)

    def test_invalid_revocation_signature_blocks_resolution(self):
        revocation = GovernanceRevocation(
            target_ref="unrelated:ref",
            revoked_at=NOW,
            reason_ref="decision:governance:revoke:2",
            signatures=(
                ApprovalSignature("principal:root", "key:root", b"X" * 64),
                ApprovalSignature("principal:root-two", "key:root-two", b"X" * 64),
            ),
        )
        snapshot = self.make_snapshot((revocation,))
        result = self.resolve(revocations=(revocation,), status_snapshot=snapshot)
        self.assertFalse(result.authorised)
        self.assertIn("signature is invalid", result.reason)

    def test_revocation_bundle_must_match_signed_status_snapshot(self):
        revocation = GovernanceRevocation(
            target_ref=self.mandate.authority_ref,
            revoked_at=NOW,
            reason_ref="decision:governance:revoke:omission",
            signatures=self.mandate.root_signatures,
        )
        snapshot = self.make_snapshot((revocation,))
        result = self.resolve(revocations=(), status_snapshot=snapshot)
        self.assertFalse(result.authorised)
        self.assertIn("does not match", result.reason)

    def test_expired_status_snapshot_fails_closed(self):
        snapshot = self.make_snapshot()
        stale = replace(
            snapshot,
            issued_at=NOW - timedelta(seconds=301),
            expires_at=NOW - timedelta(seconds=1),
        )
        result = self.resolve(status_snapshot=stale)
        self.assertFalse(result.authorised)
        self.assertIn("outside its short validity window", result.reason)

    def test_only_pinned_root_keys_can_verify_mandates(self):
        approvers_only = HSIANGovernanceResolver(self.keys[2:], self.verifier, expected_entity_ref="entity:hsian:collective", minimum_root_signatures=2)
        result = approvers_only.resolve_rule(
            self.rule, (self.mandate,), (self.decision,),
            status_snapshot=self.make_snapshot(), now=NOW
        )
        self.assertFalse(result.authorised)
        self.assertIn("trusted key", result.reason)

    def test_trust_anchor_key_expiry_disables_its_authority(self):
        expired_root = replace(self.keys[0], expires_at=NOW - timedelta(seconds=1))
        expired_root_two = replace(self.keys[1], expires_at=NOW - timedelta(seconds=1))
        resolver = HSIANGovernanceResolver((expired_root, expired_root_two, *self.keys[2:]), self.verifier, expected_entity_ref="entity:hsian:collective", minimum_root_signatures=2)
        result = resolver.resolve_rule(
            self.rule, (self.mandate,), (self.decision,),
            status_snapshot=self.make_snapshot(), now=NOW
        )
        self.assertFalse(result.authorised)
        self.assertIn("expired", result.reason)

    def test_same_public_key_cannot_be_registered_under_two_trusted_ids(self):
        duplicate = TrustedGovernanceKey(
            "key:root-alias", "principal:root-two", "root", self.keys[0].public_key
        )
        with self.assertRaisesRegex(ValueError, "public keys must be unique"):
            HSIANGovernanceResolver((*self.keys, duplicate), self.verifier, expected_entity_ref="entity:hsian:collective", minimum_root_signatures=2)

    def test_mandate_must_match_the_resolver_pinned_entity(self):
        invalid = replace(self.mandate, entity_ref="entity:another-collective")
        unsigned = replace(invalid, root_signatures=(
            ApprovalSignature("principal:root", "key:root", b"0" * 64),
            ApprovalSignature("principal:root-two", "key:root-two", b"0" * 64),
        ))
        message = unsigned.signing_bytes()
        signed = replace(unsigned, root_signatures=(
            ApprovalSignature("principal:root", "key:root",
                              self.verifier.sign(self.keys[0].public_key, message)),
            ApprovalSignature("principal:root-two", "key:root-two",
                              self.verifier.sign(self.keys[1].public_key, message)),
        ))
        result = self.resolve(mandates=(signed,))
        self.assertFalse(result.authorised)
        self.assertIn("pinned HSIAN entity", result.reason)

    def test_root_and_response_approver_roles_require_distinct_principals(self):
        root_alias = TrustedGovernanceKey(
            "key:a-root", "principal:a", "root", b"Z" * 32
        )
        with self.assertRaisesRegex(ValueError, "distinct principals"):
            HSIANGovernanceResolver(
                (*self.keys, root_alias),
                self.verifier,
                expected_entity_ref="entity:hsian:collective",
                minimum_root_signatures=2,
            )

    def test_trust_root_quorum_is_explicitly_configured_and_enforced(self):
        strict = HSIANGovernanceResolver(
            self.keys, self.verifier, expected_entity_ref="entity:hsian:collective", minimum_root_signatures=3
        )
        result = strict.resolve_rule(
            self.rule,
            (self.mandate,),
            (self.decision,),
            status_snapshot=self.make_snapshot(),
            now=NOW,
        )
        self.assertFalse(result.authorised)
        self.assertIn("at least 3 distinct governance-root signatures", result.reason)

    def test_trust_root_quorum_cannot_be_weakened_below_two(self):
        with self.assertRaisesRegex(ValueError, "at least 2"):
            HSIANGovernanceResolver(
                self.keys, self.verifier, expected_entity_ref="entity:hsian:collective", minimum_root_signatures=1
            )

    def test_missing_verifier_is_rejected_at_construction(self):
        with self.assertRaises(TypeError):
            HSIANGovernanceResolver(self.keys, None, expected_entity_ref="entity:hsian:collective", minimum_root_signatures=2)

    def test_mandate_requires_at_least_two_eligible_approvers(self):
        with self.assertRaises(ValueError):
            AuthorityMandate(
                authority_ref="authority:one",
                entity_ref="entity:hsian:collective",
                scopes=("response_rule:approve",),
                eligible_approvers=("principal:a",),
                minimum_approvals=1,
                issued_at=NOW,
                expires_at=NOW + timedelta(days=1),
                root_signatures=(
                    ApprovalSignature("principal:root", "key:root", b"0" * 64),
                    ApprovalSignature("principal:root-two", "key:root-two", b"0" * 64),
                ),
            )


if __name__ == "__main__":
    unittest.main()
