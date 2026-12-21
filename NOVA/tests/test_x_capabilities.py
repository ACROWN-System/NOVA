import unittest

from NOVA.knowledge_intelligence import ConnectorAuthorization
from NOVA.knowledge_intelligence.x_capabilities import build_x_manifest


BILLING = frozenset({
    "x:api:billing-approved",
    "x:api:credits-available-verified",
    "x:api:spend-limit-verified",
})


class XCapabilityManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_x_manifest()

    def _authorization(self, *, scopes, capabilities, token_type="user",
                       entitlements=frozenset(), resources=frozenset({"x:account:owner"})):
        return ConnectorAuthorization(
            platform_id="x",
            account_ref="x-account:owner",
            provider_scopes=frozenset(scopes),
            enabled_capabilities=frozenset(capabilities),
            resource_refs=frozenset(resources),
            provider_token_type=token_type,
            verified_entitlements=frozenset(entitlements),
        )

    def test_every_capability_requires_billing_approval_and_verified_credits(self):
        self.assertTrue(self.manifest.capabilities)
        for spec in self.manifest.capabilities:
            with self.subTest(capability=spec.name):
                self.assertEqual(set(spec.required_entitlements), BILLING)

    def test_scopes_and_nova_enablement_cannot_bypass_the_cost_gate(self):
        auth = self._authorization(
            scopes={"dm.read"},
            capabilities={"dms.events.read"},
        )
        self.assertFalse(auth.permits(self.manifest, "dms.events.read", "x:account:owner"))
        approved_only = self._authorization(
            scopes={"dm.read"},
            capabilities={"dms.events.read"},
            entitlements={"x:api:billing-approved"},
        )
        self.assertFalse(approved_only.permits(
            self.manifest, "dms.events.read", "x:account:owner"
        ))
        funded_without_limit = self._authorization(
            scopes={"dm.read"},
            capabilities={"dms.events.read"},
            entitlements={
                "x:api:billing-approved",
                "x:api:credits-available-verified",
            },
        )
        self.assertFalse(funded_without_limit.permits(
            self.manifest, "dms.events.read", "x:account:owner"
        ))
        funded = self._authorization(
            scopes={"dm.read"},
            capabilities={"dms.events.read"},
            entitlements=BILLING,
        )
        self.assertTrue(funded.permits(
            self.manifest, "dms.events.read", "x:account:owner"
        ))

    def test_dm_read_is_separate_from_post_read_and_requires_user_context(self):
        spec = self.manifest.capability("dms.events.read")
        self.assertEqual(set(spec.provider_scopes), {"dm.read"})
        self.assertEqual(spec.provider_token_types, ("user",))
        wrong_scope = self._authorization(
            scopes={"tweet.read", "users.read"},
            capabilities={"dms.events.read"},
            entitlements=BILLING,
        )
        self.assertFalse(wrong_scope.permits(
            self.manifest, "dms.events.read", "x:account:owner"
        ))
        app_only = self._authorization(
            scopes={"dm.read"},
            capabilities={"dms.events.read"},
            entitlements=BILLING,
            token_type="app",
        )
        self.assertFalse(app_only.permits(
            self.manifest, "dms.events.read", "x:account:owner"
        ))

    def test_public_search_accepts_app_or_user_token_but_not_other_types(self):
        app = self._authorization(
            scopes={"tweet.read", "users.read"},
            capabilities={"posts.search.recent"},
            entitlements=BILLING,
            token_type="app",
        )
        self.assertTrue(app.permits(
            self.manifest, "posts.search.recent", "x:account:owner"
        ))
        other = self._authorization(
            scopes={"tweet.read", "users.read"},
            capabilities={"posts.search.recent"},
            entitlements=BILLING,
            token_type="bot",
        )
        self.assertFalse(other.permits(
            self.manifest, "posts.search.recent", "x:account:owner"
        ))

    def test_writes_require_exact_scopes_cost_gate_and_confirmation(self):
        auth = self._authorization(
            scopes={"dm.write"},
            capabilities={"dms.send"},
            entitlements=BILLING,
        )
        self.assertFalse(auth.permits(self.manifest, "dms.send", "x:account:owner"))
        self.assertTrue(auth.permits(
            self.manifest, "dms.send", "x:account:owner", confirmed=True
        ))
        post_auth = self._authorization(
            scopes={"tweet.write"},
            capabilities={"posts.publish"},
            entitlements=BILLING,
        )
        self.assertFalse(post_auth.permits(
            self.manifest, "posts.publish", "x:account:owner", confirmed=False
        ))
        self.assertTrue(post_auth.permits(
            self.manifest, "posts.publish", "x:account:owner", confirmed=True
        ))

    def test_offline_access_is_not_requested_by_any_default_capability(self):
        for spec in self.manifest.capabilities:
            with self.subTest(capability=spec.name):
                self.assertNotIn("offline.access", spec.provider_scopes)

    def test_native_endpoints_preserve_dm_activity_and_post_boundaries(self):
        native = dict(self.manifest.native_features)
        self.assertEqual(native["x.api.v2.dm_events.list"], "dms.events.read")
        self.assertEqual(native["x.api.activity.dm_subscriptions.manage"], "activity.dm_subscriptions.manage")
        self.assertEqual(native["x.api.v2.posts.create"], "posts.publish")


if __name__ == "__main__":
    unittest.main()
