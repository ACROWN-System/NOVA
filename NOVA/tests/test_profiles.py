import unittest

from NOVA.knowledge_intelligence import (
    AccessContext,
    ExternalAccountLink,
    ProfileField,
    SubjectProfile,
)


class PortableProfileTests(unittest.TestCase):
    def test_field_level_visibility_keeps_private_contact_out_of_public_projection(self):
        profile = SubjectProfile(
            profile_id="profile:emperor-hsian",
            subject_id="entity:emperor-hsian",
            subject_type="integrated_entity",
            profile_type="institutional",
            fields=(
                ProfileField.from_value(
                    "display_name", "Emperor HSIAN", ("profile:public:read",)
                ),
                ProfileField.from_value(
                    "email", "private@example.invalid", ("profile:private:read",)
                ),
                ProfileField.from_value(
                    "mandate", "Human–SI integrated entity", ("collective:profile:read",)
                ),
            ),
        )
        public = profile.visible_fields(AccessContext(frozenset({"profile:public:read"})))
        self.assertEqual(public, {"display_name": "Emperor HSIAN"})
        collective = profile.visible_fields(
            AccessContext(frozenset({"profile:public:read", "collective:profile:read"}))
        )
        self.assertIn("mandate", collective)
        self.assertNotIn("email", collective)

    def test_human_and_institutional_profiles_are_distinct_subjects(self):
        human = SubjectProfile(
            "profile:operator", "principal:human-1", "human", "personal", (),
        )
        entity = SubjectProfile(
            "profile:emperor", "entity:emperor-hsian", "integrated_entity", "institutional", (),
        )
        self.assertNotEqual(human.subject_id, entity.subject_id)
        self.assertNotEqual(human.subject_type, entity.subject_type)

    def test_profile_fields_require_explicit_visibility_scopes(self):
        with self.assertRaisesRegex(ValueError, "visibility scopes"):
            ProfileField.from_value("display_name", "Example", ())

    def test_profile_field_values_are_detached(self):
        field = ProfileField.from_value(
            "skills", ["Python", "security"], ("profile:public:read",)
        )
        returned = field.value
        returned.append("mutated")
        self.assertEqual(field.value, ["Python", "security"])

    def test_verified_account_link_does_not_create_connector_permissions(self):
        link = ExternalAccountLink(
            subject_id="entity:emperor-hsian",
            platform_id="slack",
            account_ref="slack:user:U123",
            proof_method="oauth_authorization",
            proof_reference="audit:proof-2026-001",
            verified_at="2026-12-21T10:00:00+05:30",
            consent_scopes=("identity:link:read",),
        )
        self.assertTrue(link.is_active)
        self.assertEqual(link.consent_scopes, ("identity:link:read",))
        # The link intentionally has no message or connector capability fields.

    def test_revoked_account_link_is_inactive(self):
        link = ExternalAccountLink(
            subject_id="entity:emperor-hsian",
            platform_id="discord",
            account_ref="discord:user:12345",
            proof_method="signed_challenge",
            proof_reference="audit:proof-2026-002",
            verified_at="2026-12-20T10:00:00Z",
            consent_scopes=("identity:link:read",),
            active=False,
            revoked_at="2026-12-21T10:00:00Z",
        )
        self.assertFalse(link.is_active)

    def test_account_link_rejects_revoked_but_active_and_invalid_proof_method(self):
        with self.assertRaisesRegex(ValueError, "cannot remain active"):
            ExternalAccountLink(
                "entity:one", "slack", "slack:user:U1", "oauth_authorization",
                "audit:proof", "2026-12-21T10:00:00Z",
                ("identity:link:read",), active=True, revoked_at="2026-12-22T00:00:00Z",
            )
        with self.assertRaises(ValueError):
            ExternalAccountLink(
                "entity:one", "slack", "slack:user:U1", "username_match",
                "audit:proof", "2026-12-21T10:00:00Z", ("identity:link:read",),
            )


if __name__ == "__main__":
    unittest.main()
