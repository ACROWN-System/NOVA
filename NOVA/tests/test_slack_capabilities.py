import unittest

from NOVA.knowledge_intelligence import (
    CapabilitySpec,
    ConnectorAuthorization,
    authorize_connector_operation,
)
from NOVA.knowledge_intelligence.slack_capabilities import build_slack_manifest
from NOVA.knowledge_intelligence.records import AccessContext


class SlackCapabilityManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_slack_manifest()

    def test_manifest_covers_distinct_channel_dm_file_canvas_list_and_profile_capabilities(self):
        expected = {
            "messages.history.public",
            "messages.history.private",
            "messages.history.dm",
            "messages.history.group_dm",
            "conversations.discover.dm",
            "conversations.discover.group_dm",
            "files.read",
            "canvases.read",
            "lists.read",
            "reactions.read",
            "users.read",
            "users.email.read",
            "profiles.update.self",
        }
        actual = {item.name for item in self.manifest.capabilities}
        self.assertTrue(expected.issubset(actual))

    def test_native_platform_features_are_preserved(self):
        native = dict(self.manifest.native_features)
        self.assertEqual(native["slack.canvases.getcontent"], "canvases.read")
        self.assertEqual(native["slack.slacklists.items.list"], "lists.read")
        self.assertEqual(native["slack.files.external_upload"], "files.upload_external")
        self.assertEqual(native["slack.users.profile.set.self"], "profiles.update.self")

    def test_personal_dm_reads_and_discovery_require_user_token_type(self):
        for name in (
            "conversations.discover.dm", "conversations.discover.group_dm",
            "messages.history.dm", "messages.history.group_dm",
            "messages.threads.dm", "messages.threads.group_dm",
        ):
            with self.subTest(capability=name):
                self.assertEqual(
                    self.manifest.capability(name).provider_token_types, ("user",)
                )

    def test_write_and_destructive_capabilities_require_action_confirmation(self):
        by_name = {item.name: item for item in self.manifest.capabilities}
        for name in (
            "messages.publish", "messages.update", "messages.delete",
            "files.upload_external", "files.delete", "canvases.write", "canvases.delete",
            "lists.write", "lists.delete", "profiles.update.self",
            "channels.invite", "groups.invite",
        ):
            with self.subTest(capability=name):
                self.assertTrue(by_name[name].requires_confirmation)

    def test_profile_email_is_a_separate_scope_from_basic_user_read(self):
        spec = self.manifest.capability("users.email.read")
        self.assertEqual(set(spec.provider_scopes), {"users:read", "users:read.email"})

    def test_provider_scope_alone_does_not_enable_message_publication(self):
        spec = self.manifest.capability("messages.publish")
        authorization = ConnectorAuthorization(
            platform_id="slack",
            account_ref="slack-account:emperor-hsian",
            provider_scopes=frozenset({"chat:write"}),
            enabled_capabilities=frozenset(),
            resource_refs=frozenset({"slack:channel:C123"}),
        )
        with self.assertRaises(PermissionError):
            authorize_connector_operation(
                self.manifest,
                authorization,
                spec.name,
                "slack:channel:C123",
                AccessContext(frozenset({"entity:emperor:messages:publish"})),
                ("entity:emperor:messages:publish",),
                confirmed=True,
            )


    def test_lists_require_a_verified_workspace_plan_entitlement(self):
        no_plan = ConnectorAuthorization(
            platform_id="slack",
            account_ref="slack-account:emperor-hsian",
            provider_scopes=frozenset({"lists:read"}),
            enabled_capabilities=frozenset({"lists.read"}),
            resource_refs=frozenset({"slack:list:F123"}),
        )
        self.assertFalse(
            no_plan.permits(self.manifest, "lists.read", "slack:list:F123")
        )
        eligible = ConnectorAuthorization(
            platform_id="slack",
            account_ref="slack-account:emperor-hsian",
            provider_scopes=frozenset({"lists:read"}),
            enabled_capabilities=frozenset({"lists.read"}),
            resource_refs=frozenset({"slack:list:F123"}),
            verified_entitlements=frozenset({"slack:workspace:lists"}),
        )
        self.assertTrue(
            eligible.permits(self.manifest, "lists.read", "slack:list:F123")
        )

    def test_self_profile_update_requires_user_token_and_confirmation(self):
        bot = ConnectorAuthorization(
            platform_id="slack",
            account_ref="slack-account:emperor-hsian",
            provider_scopes=frozenset({"users.profile:write"}),
            enabled_capabilities=frozenset({"profiles.update.self"}),
            resource_refs=frozenset({"slack:user:U123"}),
            provider_token_type="bot",
        )
        self.assertFalse(
            bot.permits(self.manifest, "profiles.update.self", "slack:user:U123", confirmed=True)
        )
        user = ConnectorAuthorization(
            platform_id="slack",
            account_ref="slack-account:emperor-hsian",
            provider_scopes=frozenset({"users.profile:write"}),
            enabled_capabilities=frozenset({"profiles.update.self"}),
            resource_refs=frozenset({"slack:user:U123"}),
            provider_token_type="user",
        )
        self.assertFalse(
            user.permits(self.manifest, "profiles.update.self", "slack:user:U123")
        )
        self.assertTrue(
            user.permits(self.manifest, "profiles.update.self", "slack:user:U123", confirmed=True)
        )

    def test_deprecated_reminders_and_files_upload_method_are_not_advertised(self):
        names = {item.name for item in self.manifest.capabilities}
        native = dict(self.manifest.native_features)
        self.assertNotIn("reminders.create", names)
        self.assertNotIn("files.upload", names)
        self.assertIn("slack.files.external_upload", native)
        self.assertIn("slack.files.external_upload", native)


if __name__ == "__main__":
    unittest.main()
