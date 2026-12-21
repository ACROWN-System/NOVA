import unittest

from NOVA.knowledge_intelligence import (
    CapabilitySpec,
    ConnectorAuthorization,
    ConnectorManifest,
    ConnectorRegistry,
)


class ConnectorPermissionTests(unittest.TestCase):
    def setUp(self):
        self.manifest = ConnectorManifest(
            platform_id="slack",
            version="1",
            capabilities=(
                CapabilitySpec("messages.search", "read", ("search:read",)),
                CapabilitySpec("messages.read_dm", "read", ("im:history",)),
                CapabilitySpec("messages.publish", "write", ("chat:write",)),
                CapabilitySpec("messages.delete", "admin", ("chat:write",), True),
            ),
            native_features=(
                ("slack.canvas.read", "messages.search"),
                ("slack.workflow.publish", "messages.publish"),
            ),
        )
        self.authorization = ConnectorAuthorization(
            platform_id="slack",
            account_ref="account:emperor-hsian",
            provider_scopes=frozenset({"search:read", "im:history", "chat:write"}),
            enabled_capabilities=frozenset({"messages.search", "messages.read_dm"}),
            resource_refs=frozenset({"slack:workspace:W1", "slack:dm:D1"}),
            expires_at="2026-12-22T00:00:00Z",
        )

    def test_external_provider_scope_alone_does_not_enable_nova_operation(self):
        self.assertFalse(
            self.authorization.permits(
                self.manifest, "messages.publish", "slack:workspace:W1",
                now="2026-12-21T12:00:00Z",
            )
        )

    def test_operation_must_be_enabled_for_exact_resource(self):
        self.assertTrue(
            self.authorization.permits(
                self.manifest, "messages.read_dm", "slack:dm:D1",
                now="2026-12-21T12:00:00Z",
            )
        )
        self.assertFalse(
            self.authorization.permits(
                self.manifest, "messages.read_dm", "slack:dm:D2",
                now="2026-12-21T12:00:00Z",
            )
        )

    def test_provider_scope_is_also_required(self):
        restricted = ConnectorAuthorization(
            platform_id="slack", account_ref="account:one",
            provider_scopes=frozenset({"search:read"}),
            enabled_capabilities=frozenset({"messages.read_dm"}),
            resource_refs=frozenset({"slack:dm:D1"}),
        )
        self.assertFalse(
            restricted.permits(
                self.manifest, "messages.read_dm", "slack:dm:D1",
            )
        )

    def test_destructive_capability_requires_separate_confirmation(self):
        configured = ConnectorAuthorization(
            platform_id="slack", account_ref="account:one",
            provider_scopes=frozenset({"chat:write"}),
            enabled_capabilities=frozenset({"messages.delete"}),
            resource_refs=frozenset({"slack:channel:C1"}),
        )
        self.assertFalse(
            configured.permits(self.manifest, "messages.delete", "slack:channel:C1")
        )
        self.assertTrue(
            configured.permits(
                self.manifest, "messages.delete", "slack:channel:C1", confirmed=True,
            )
        )

    def test_expired_authorization_fails_closed(self):
        expired = ConnectorAuthorization(
            platform_id="slack", account_ref="account:one",
            provider_scopes=frozenset({"search:read"}),
            enabled_capabilities=frozenset({"messages.search"}),
            resource_refs=frozenset({"slack:workspace:W1"}),
            expires_at="2026-12-20T00:00:00Z",
        )
        self.assertFalse(
            expired.permits(
                self.manifest, "messages.search", "slack:workspace:W1",
                now="2026-12-21T12:00:00Z",
            )
        )

    def test_native_feature_mapping_is_preserved(self):
        self.assertEqual(
            dict(self.manifest.native_features)["slack.workflow.publish"],
            "messages.publish",
        )

    def test_connector_registry_rejects_duplicate_and_unknown_platforms(self):
        registry = ConnectorRegistry([self.manifest])
        self.assertEqual(registry.platforms(), ("slack",))
        with self.assertRaises(ValueError):
            registry.register(self.manifest)
        with self.assertRaises(KeyError):
            registry.get("discord")


if __name__ == "__main__":
    unittest.main()
