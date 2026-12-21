"""Discord-native capability catalog for NOVA's connector framework.

Gateway intents, OAuth scopes and permission bitfields are distinct provider
requirements. Installing a bot does not automatically confer all capabilities.
Bot DMs mean messages sent to the bot, not a user's complete private DM history.
"""
from __future__ import annotations
from .connectors import CapabilitySpec, ConnectorManifest


def build_discord_manifest() -> ConnectorManifest:
    capabilities = (
        CapabilitySpec("guild.messages.read", "read", ("bot",), provider_requirements=(
            "gateway_intent:GUILD_MESSAGES", "gateway_intent:MESSAGE_CONTENT",
            "permission:VIEW_CHANNEL", "permission:READ_MESSAGE_HISTORY",
        )),
        CapabilitySpec("guild.threads.read", "read", ("bot",), provider_requirements=(
            "gateway_intent:GUILD_MESSAGES", "gateway_intent:MESSAGE_CONTENT",
            "permission:VIEW_CHANNEL", "permission:READ_MESSAGE_HISTORY",
        )),
        CapabilitySpec("guild.members.read", "read", ("bot",), provider_requirements=(
            "gateway_intent:GUILD_MEMBERS",
        )),
        CapabilitySpec("guild.presences.read", "read", ("bot",), provider_requirements=(
            "gateway_intent:GUILD_PRESENCES",
        )),
        CapabilitySpec("bot_dm.receive", "read", ("bot",), provider_requirements=(
            "gateway_intent:DIRECT_MESSAGES", "gateway_intent:MESSAGE_CONTENT",
        )),
        CapabilitySpec("interactions.receive", "read", ("applications.commands",)),
        CapabilitySpec("interactions.respond", "write", ("applications.commands",), True),
        CapabilitySpec("guild.messages.send", "write", ("bot",), True, provider_requirements=(
            "permission:VIEW_CHANNEL", "permission:SEND_MESSAGES",
        )),
        CapabilitySpec("guild.messages.delete", "admin", ("bot",), True, provider_requirements=(
            "permission:VIEW_CHANNEL", "permission:MANAGE_MESSAGES",
        )),
        CapabilitySpec("guild.reactions.read", "read", ("bot",), provider_requirements=(
            "gateway_intent:GUILD_MESSAGE_REACTIONS",
            "permission:VIEW_CHANNEL", "permission:READ_MESSAGE_HISTORY",
        )),
        CapabilitySpec("guild.reactions.add", "write", ("bot",), True, provider_requirements=(
            "permission:ADD_REACTIONS",
        )),
        CapabilitySpec("guild.voice.state.read", "read", ("bot",), provider_requirements=(
            "gateway_intent:GUILD_VOICE_STATES",
        )),
        CapabilitySpec("guild.voice.connect", "write", ("bot",), True, provider_requirements=(
            "permission:CONNECT",
        )),
        CapabilitySpec("guild.voice.speak", "write", ("bot",), True, provider_requirements=(
            "permission:CONNECT", "permission:SPEAK",
        )),
        CapabilitySpec("guild.scheduled_events.read", "read", ("bot",), provider_requirements=(
            "gateway_intent:GUILD_SCHEDULED_EVENTS",
        )),
    )
    native_features = (
        ("discord.gateway.guild_messages", "guild.messages.read"),
        ("discord.gateway.guild_members", "guild.members.read"),
        ("discord.gateway.guild_presences", "guild.presences.read"),
        ("discord.gateway.direct_messages", "bot_dm.receive"),
        ("discord.interactions.commands", "interactions.receive"),
        ("discord.interactions.respond", "interactions.respond"),
        ("discord.channel.send_message", "guild.messages.send"),
        ("discord.channel.delete_message", "guild.messages.delete"),
        ("discord.gateway.voice_states", "guild.voice.state.read"),
        ("discord.voice.connect", "guild.voice.connect"),
        ("discord.voice.speak", "guild.voice.speak"),
        ("discord.gateway.scheduled_events", "guild.scheduled_events.read"),
    )
    return ConnectorManifest(
        platform_id="discord",
        version="1.0.0",
        capabilities=capabilities,
        native_features=native_features,
    )


__all__ = ["build_discord_manifest"]
