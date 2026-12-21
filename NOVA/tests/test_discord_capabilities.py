import unittest

from NOVA.knowledge_intelligence import ConnectorAuthorization
from NOVA.knowledge_intelligence.discord_capabilities import build_discord_manifest


class DiscordCapabilityManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_discord_manifest()

    def test_guild_message_read_requires_gateway_intents_and_channel_permissions(self):
        incomplete = ConnectorAuthorization(
            platform_id="discord", account_ref="discord-app:community-bot",
            provider_scopes=frozenset({"bot"}),
            enabled_capabilities=frozenset({"guild.messages.read"}),
            resource_refs=frozenset({"discord:channel:C1"}),
            verified_requirements=frozenset({"permission:VIEW_CHANNEL", "permission:READ_MESSAGE_HISTORY"}),
        )
        self.assertFalse(incomplete.permits(self.manifest, "guild.messages.read", "discord:channel:C1"))
        complete = ConnectorAuthorization(
            platform_id="discord", account_ref="discord-app:community-bot",
            provider_scopes=frozenset({"bot"}),
            enabled_capabilities=frozenset({"guild.messages.read"}),
            resource_refs=frozenset({"discord:channel:C1"}),
            verified_requirements=frozenset({
                "gateway_intent:GUILD_MESSAGES", "gateway_intent:MESSAGE_CONTENT",
                "permission:VIEW_CHANNEL", "permission:READ_MESSAGE_HISTORY",
            }),
        )
        self.assertTrue(complete.permits(self.manifest, "guild.messages.read", "discord:channel:C1"))

    def test_bot_dm_receiving_is_not_a_claim_of_general_user_dm_history(self):
        names = {item.name for item in self.manifest.capabilities}
        self.assertIn("bot_dm.receive", names)
        self.assertNotIn("user.dms.history.read", names)
        self.assertIn("gateway_intent:DIRECT_MESSAGES", self.manifest.capability("bot_dm.receive").provider_requirements)

    def test_destructive_delete_requires_permission_and_action_confirmation(self):
        auth = ConnectorAuthorization(
            platform_id="discord", account_ref="discord-app:community-bot",
            provider_scopes=frozenset({"bot"}),
            enabled_capabilities=frozenset({"guild.messages.delete"}),
            resource_refs=frozenset({"discord:channel:C1"}),
            verified_requirements=frozenset({"permission:VIEW_CHANNEL", "permission:MANAGE_MESSAGES"}),
        )
        self.assertFalse(auth.permits(self.manifest, "guild.messages.delete", "discord:channel:C1"))
        self.assertTrue(auth.permits(self.manifest, "guild.messages.delete", "discord:channel:C1", confirmed=True))

    def test_voice_and_scheduled_event_features_remain_platform_specific(self):
        names = {item.name for item in self.manifest.capabilities}
        self.assertTrue({"guild.voice.state.read", "guild.voice.connect", "guild.voice.speak", "guild.scheduled_events.read"}.issubset(names))
        native = dict(self.manifest.native_features)
        self.assertEqual(native["discord.gateway.voice_states"], "guild.voice.state.read")
        self.assertEqual(native["discord.gateway.scheduled_events"], "guild.scheduled_events.read")


if __name__ == "__main__":
    unittest.main()
