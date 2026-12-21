import unittest

from NOVA.knowledge_intelligence import (
    AccessContext,
    CapabilitySpec,
    ConnectorAuthorization,
    ConnectorManifest,
    authorize_connector_operation,
)


class CombinedConnectorAndEntityAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.manifest = ConnectorManifest(
            platform_id="slack",
            version="1",
            capabilities=(
                CapabilitySpec("messages.publish", "write", ("chat:write",)),
                CapabilitySpec("messages.delete", "admin", ("chat:write",), True),
            ),
            native_features=(),
        )
        self.authorization = ConnectorAuthorization(
            platform_id="slack",
            account_ref="account:emperor-hsian",
            provider_scopes=frozenset({"chat:write"}),
            enabled_capabilities=frozenset({"messages.publish", "messages.delete"}),
            resource_refs=frozenset({"slack:channel:C1"}),
            expires_at="2026-12-22T00:00:00Z",
        )

    def test_operation_requires_both_platform_and_entity_authority(self):
        with self.assertRaisesRegex(PermissionError, "entity-level"):
            authorize_connector_operation(
                self.manifest,
                self.authorization,
                "messages.publish",
                "slack:channel:C1",
                AccessContext(frozenset({"entity:emperor:messages:read"})),
                ("entity:emperor:messages:publish",),
                now="2026-12-21T12:00:00Z",
            )

        self.assertTrue(
            authorize_connector_operation(
                self.manifest,
                self.authorization,
                "messages.publish",
                "slack:channel:C1",
                AccessContext(frozenset({"entity:emperor:messages:publish"})),
                ("entity:emperor:messages:publish",),
                now="2026-12-21T12:00:00Z",
            )
        )

    def test_entity_authority_cannot_override_missing_platform_scope(self):
        platform_limited = ConnectorAuthorization(
            platform_id="slack",
            account_ref="account:emperor-hsian",
            provider_scopes=frozenset(),
            enabled_capabilities=frozenset({"messages.publish"}),
            resource_refs=frozenset({"slack:channel:C1"}),
        )
        with self.assertRaisesRegex(PermissionError, "connector operation"):
            authorize_connector_operation(
                self.manifest,
                platform_limited,
                "messages.publish",
                "slack:channel:C1",
                AccessContext(frozenset({"entity:emperor:messages:publish"})),
                ("entity:emperor:messages:publish",),
            )

    def test_high_impact_action_needs_confirmation_and_entity_scope(self):
        access = AccessContext(frozenset({"entity:emperor:messages:delete"}))
        args = (
            self.manifest,
            self.authorization,
            "messages.delete",
            "slack:channel:C1",
            access,
            ("entity:emperor:messages:delete",),
        )
        with self.assertRaisesRegex(PermissionError, "connector operation"):
            authorize_connector_operation(*args, now="2026-12-21T12:00:00Z")
        self.assertTrue(
            authorize_connector_operation(
                *args, now="2026-12-21T12:00:00Z", confirmed=True
            )
        )

    def test_empty_entity_scope_requirement_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least one"):
            authorize_connector_operation(
                self.manifest,
                self.authorization,
                "messages.publish",
                "slack:channel:C1",
                AccessContext(frozenset({"entity:emperor:messages:publish"})),
                (),
                now="2026-12-21T12:00:00Z",
            )

    def test_unlisted_platform_resource_is_rejected_even_with_entity_authority(self):
        with self.assertRaisesRegex(PermissionError, "connector operation"):
            authorize_connector_operation(
                self.manifest,
                self.authorization,
                "messages.publish",
                "slack:channel:C2",
                AccessContext(frozenset({"entity:emperor:messages:publish"})),
                ("entity:emperor:messages:publish",),
                now="2026-12-21T12:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
