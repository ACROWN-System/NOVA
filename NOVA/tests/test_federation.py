import unittest
from datetime import datetime, timezone

from NOVA.knowledge_intelligence import (
    EntityAccessGrant,
    EntityRelationship,
    EntityRepresentation,
    build_federated_access_context,
)


class FederationPolicyTests(unittest.TestCase):
    def setUp(self):
        self.relation = EntityRelationship(
            relationship_id="rel:emperor-to-councilor",
            source_entity_id="entity:emperor-hsian",
            target_entity_id="entity:councilor-hsian",
            relationship_type="council_membership",
        )
        self.representations = [
            EntityRepresentation(
                principal_id="principal:operator",
                entity_id="entity:emperor-hsian",
                role_id="role:human-representative",
                granted_scopes=("entity:emperor-hsian:private:read",),
            ),
            EntityRepresentation(
                principal_id="principal:operator",
                entity_id="entity:councilor-hsian",
                role_id="role:councilor",
                granted_scopes=("entity:councilor-hsian:private:read",),
            ),
        ]

    def test_selected_representation_does_not_merge_other_entity_scopes(self):
        context = build_federated_access_context(
            "principal:operator", "entity:emperor-hsian",
            self.representations, [self.relation], [],
        )
        self.assertEqual(
            context.granted_scopes,
            frozenset({"entity:emperor-hsian:private:read"}),
        )
        self.assertNotIn("entity:councilor-hsian:private:read", context.granted_scopes)

    def test_relationship_alone_does_not_grant_access(self):
        context = build_federated_access_context(
            "principal:operator", "entity:councilor-hsian",
            self.representations, [self.relation], [],
        )
        self.assertNotIn("collective:knowledge:read", context.granted_scopes)

    def test_explicit_relationship_grant_enables_collective_assimilation_scope(self):
        grant = EntityAccessGrant(
            grant_id="grant:collective-read",
            relationship_id=self.relation.relationship_id,
            grantor_entity_id="entity:emperor-hsian",
            grantee_entity_id="entity:councilor-hsian",
            scopes=("collective:knowledge:read", "project:shared:read"),
        )
        context = build_federated_access_context(
            "principal:operator", "entity:councilor-hsian",
            self.representations, [self.relation], [grant],
        )
        self.assertIn("collective:knowledge:read", context.granted_scopes)
        self.assertIn("project:shared:read", context.granted_scopes)

    def test_grant_cannot_be_reversed_or_reassigned_to_another_entity(self):
        reversed_grant = EntityAccessGrant(
            grant_id="grant:wrong-direction",
            relationship_id=self.relation.relationship_id,
            grantor_entity_id="entity:councilor-hsian",
            grantee_entity_id="entity:emperor-hsian",
            scopes=("collective:knowledge:read",),
        )
        with self.assertRaisesRegex(ValueError, "direction"):
            build_federated_access_context(
                "principal:operator", "entity:emperor-hsian",
                self.representations, [self.relation], [reversed_grant],
            )

    def test_expired_and_not_yet_valid_grants_are_not_applied(self):
        expired = EntityAccessGrant(
            grant_id="grant:expired",
            relationship_id=self.relation.relationship_id,
            grantor_entity_id=self.relation.source_entity_id,
            grantee_entity_id=self.relation.target_entity_id,
            scopes=("collective:knowledge:read",),
            expires_at="2026-12-20T00:00:00Z",
        )
        future = EntityAccessGrant(
            grant_id="grant:future",
            relationship_id=self.relation.relationship_id,
            grantor_entity_id=self.relation.source_entity_id,
            grantee_entity_id=self.relation.target_entity_id,
            scopes=("collective:knowledge:write",),
            valid_from="2026-12-22T00:00:00Z",
        )
        context = build_federated_access_context(
            "principal:operator", "entity:councilor-hsian",
            self.representations, [self.relation], [expired, future],
            now=datetime(2026, 12, 21, tzinfo=timezone.utc),
        )
        self.assertNotIn("collective:knowledge:read", context.granted_scopes)
        self.assertNotIn("collective:knowledge:write", context.granted_scopes)

    def test_inactive_relationship_disables_its_grants(self):
        inactive = EntityRelationship(
            self.relation.relationship_id, self.relation.source_entity_id,
            self.relation.target_entity_id, self.relation.relationship_type, active=False,
        )
        grant = EntityAccessGrant(
            "grant:inactive", self.relation.relationship_id,
            self.relation.source_entity_id, self.relation.target_entity_id,
            ("collective:knowledge:read",),
        )
        context = build_federated_access_context(
            "principal:operator", "entity:councilor-hsian",
            self.representations, [inactive], [grant],
        )
        self.assertNotIn("collective:knowledge:read", context.granted_scopes)

    def test_no_transitive_grant_propagation(self):
        second = EntityRelationship(
            "rel:councilor-to-member", "entity:councilor-hsian",
            "entity:member-hsian", "collaboration",
        )
        grant = EntityAccessGrant(
            "grant:to-councilor", self.relation.relationship_id,
            self.relation.source_entity_id, self.relation.target_entity_id,
            ("collective:knowledge:read",),
        )
        member_rep = EntityRepresentation(
            "principal:member", "entity:member-hsian", "role:member", (),
        )
        context = build_federated_access_context(
            "principal:member", "entity:member-hsian",
            [member_rep], [self.relation, second], [grant],
        )
        self.assertNotIn("collective:knowledge:read", context.granted_scopes)


    def test_explicit_multi_hop_collective_delegation_is_bounded_and_narrows(self):
        second_relation = EntityRelationship(
            "rel:councilor-to-member",
            "entity:councilor-hsian",
            "entity:member-hsian",
            "collective_participation",
        )
        root = EntityAccessGrant(
            grant_id="grant:emperor-to-councilor",
            relationship_id=self.relation.relationship_id,
            grantor_entity_id="entity:emperor-hsian",
            grantee_entity_id="entity:councilor-hsian",
            scopes=("collective:knowledge:read", "collective:knowledge:contribute"),
            delegable_scopes=("collective:knowledge:read",),
            max_delegation_depth=2,
        )
        child = EntityAccessGrant(
            grant_id="grant:councilor-to-member",
            relationship_id=second_relation.relationship_id,
            grantor_entity_id="entity:councilor-hsian",
            grantee_entity_id="entity:member-hsian",
            scopes=("collective:knowledge:read",),
            parent_grant_id=root.grant_id,
            issuer_principal_id="principal:councilor-delegate",
            delegable_scopes=("collective:knowledge:read",),
            max_delegation_depth=1,
        )
        councilor_delegate = EntityRepresentation(
            principal_id="principal:councilor-delegate",
            entity_id="entity:councilor-hsian",
            role_id="role:knowledge-steward",
            granted_scopes=("collective:knowledge:read",),
            delegable_scopes=("collective:knowledge:read",),
        )
        member = EntityRepresentation(
            principal_id="principal:member",
            entity_id="entity:member-hsian",
            role_id="role:member",
            granted_scopes=("entity:member-hsian:private:read",),
        )
        context = build_federated_access_context(
            "principal:member",
            "entity:member-hsian",
            [member, councilor_delegate],
            [self.relation, second_relation],
            [root, child],
        )
        self.assertIn("collective:knowledge:read", context.granted_scopes)
        self.assertNotIn("collective:knowledge:contribute", context.granted_scopes)
        self.assertNotIn("entity:emperor-hsian:private:read", context.granted_scopes)

    def test_delegation_relationship_alone_does_not_create_a_derived_grant(self):
        second = EntityRelationship(
            "rel:councilor-to-member",
            "entity:councilor-hsian",
            "entity:member-hsian",
            "collaboration",
        )
        member = EntityRepresentation(
            "principal:member", "entity:member-hsian", "role:member", (),
        )
        context = build_federated_access_context(
            "principal:member", "entity:member-hsian",
            [member], [self.relation, second], [],
        )
        self.assertNotIn("collective:knowledge:read", context.granted_scopes)

    def test_parent_revocation_disables_all_descendant_grants(self):
        second = EntityRelationship(
            "rel:councilor-to-member", "entity:councilor-hsian",
            "entity:member-hsian", "collaboration",
        )
        revoked_root = EntityAccessGrant(
            "grant:root-revoked", self.relation.relationship_id,
            self.relation.source_entity_id, self.relation.target_entity_id,
            ("collective:knowledge:read",),
            active=False,
            delegable_scopes=("collective:knowledge:read",),
            max_delegation_depth=1,
        )
        child = EntityAccessGrant(
            "grant:derived", second.relationship_id,
            second.source_entity_id, second.target_entity_id,
            ("collective:knowledge:read",),
            parent_grant_id=revoked_root.grant_id,
            issuer_principal_id="principal:councilor-delegate",
        )
        councilor_delegate = EntityRepresentation(
            "principal:councilor-delegate", "entity:councilor-hsian",
            "role:steward", ("collective:knowledge:read",),
            delegable_scopes=("collective:knowledge:read",),
        )
        member = EntityRepresentation("principal:member", "entity:member-hsian", "role:member", ())
        context = build_federated_access_context(
            "principal:member", "entity:member-hsian",
            [member, councilor_delegate], [self.relation, second],
            [revoked_root, child],
        )
        self.assertNotIn("collective:knowledge:read", context.granted_scopes)

    def test_loss_of_issuer_delegation_authority_disables_child_grant(self):
        second = EntityRelationship(
            "rel:councilor-to-member", "entity:councilor-hsian",
            "entity:member-hsian", "collaboration",
        )
        root = EntityAccessGrant(
            "grant:root", self.relation.relationship_id,
            self.relation.source_entity_id, self.relation.target_entity_id,
            ("collective:knowledge:read",),
            delegable_scopes=("collective:knowledge:read",),
            max_delegation_depth=1,
        )
        child = EntityAccessGrant(
            "grant:child", second.relationship_id,
            second.source_entity_id, second.target_entity_id,
            ("collective:knowledge:read",),
            parent_grant_id=root.grant_id,
            issuer_principal_id="principal:councilor-delegate",
        )
        issuer_without_delegation = EntityRepresentation(
            "principal:councilor-delegate", "entity:councilor-hsian",
            "role:reader", ("collective:knowledge:read",),
        )
        member = EntityRepresentation("principal:member", "entity:member-hsian", "role:member", ())
        context = build_federated_access_context(
            "principal:member", "entity:member-hsian",
            [member, issuer_without_delegation], [self.relation, second],
            [root, child],
        )
        self.assertNotIn("collective:knowledge:read", context.granted_scopes)

    def test_delegate_cannot_expand_scope_or_chain_depth(self):
        second = EntityRelationship(
            "rel:councilor-to-member", "entity:councilor-hsian",
            "entity:member-hsian", "collaboration",
        )
        root = EntityAccessGrant(
            "grant:root", self.relation.relationship_id,
            self.relation.source_entity_id, self.relation.target_entity_id,
            ("collective:knowledge:read",),
            delegable_scopes=("collective:knowledge:read",),
            max_delegation_depth=1,
        )
        issuer = EntityRepresentation(
            "principal:councilor-delegate", "entity:councilor-hsian",
            "role:steward", ("collective:knowledge:read", "collective:knowledge:contribute"),
            delegable_scopes=("collective:knowledge:read", "collective:knowledge:contribute"),
        )
        member = EntityRepresentation("principal:member", "entity:member-hsian", "role:member", ())
        broad_child = EntityAccessGrant(
            "grant:child-broad", second.relationship_id,
            second.source_entity_id, second.target_entity_id,
            ("collective:knowledge:read", "collective:knowledge:contribute"),
            parent_grant_id=root.grant_id,
            issuer_principal_id="principal:councilor-delegate",
        )
        with self.assertRaisesRegex(ValueError, "delegable scopes"):
            build_federated_access_context(
                "principal:member", "entity:member-hsian",
                [member, issuer], [self.relation, second], [root, broad_child],
            )
        depth_child = EntityAccessGrant(
            "grant:child-depth", second.relationship_id,
            second.source_entity_id, second.target_entity_id,
            ("collective:knowledge:read",),
            parent_grant_id=root.grant_id,
            issuer_principal_id="principal:councilor-delegate",
            max_delegation_depth=1,
            delegable_scopes=("collective:knowledge:read",),
        )
        with self.assertRaisesRegex(ValueError, "strictly decrease"):
            build_federated_access_context(
                "principal:member", "entity:member-hsian",
                [member, issuer], [self.relation, second], [root, depth_child],
            )

    def test_stale_authority_status_fails_closed_when_freshness_is_required(self):
        fresh_root = EntityAccessGrant(
            "grant:freshness", self.relation.relationship_id,
            self.relation.source_entity_id, self.relation.target_entity_id,
            ("collective:knowledge:read",),
            status_observed_at="2026-12-21T11:59:00Z",
        )
        context = build_federated_access_context(
            "principal:operator", "entity:councilor-hsian",
            self.representations, [self.relation], [fresh_root],
            now="2026-12-21T12:01:00Z",
            max_status_age_seconds=30,
        )
        self.assertNotIn("collective:knowledge:read", context.granted_scopes)

    def test_representation_is_required_even_when_entity_is_related(self):
        with self.assertRaises(PermissionError):
            build_federated_access_context(
                "principal:outsider", "entity:councilor-hsian",
                self.representations, [self.relation], [],
            )


if __name__ == "__main__":
    unittest.main()
