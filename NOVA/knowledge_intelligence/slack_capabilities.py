"""Verified Slack capability manifest for NOVA's platform-neutral connector layer.

This describes official Slack Web API operations and required provider scopes.
It does not claim that a particular token, workspace plan or native integration
has granted those scopes. Each live ConnectorAuthorization must be built from
the separately verified installation and resource allowlists.
"""

from __future__ import annotations

from .connectors import CapabilitySpec, ConnectorManifest


def build_slack_manifest() -> ConnectorManifest:
    """Return the reviewed Slack capability catalog.

    Write capabilities require per-action confirmation by default. Deprecated
    APIs are omitted. Plan-specific availability (for example Slack Lists) is
    verified by the adapter at runtime and is not inferred from OAuth scopes.
    """
    capabilities = (
        CapabilitySpec("messages.history.public", "read", ("channels:history",)),
        CapabilitySpec("messages.history.private", "read", ("groups:history",)),
        CapabilitySpec("conversations.discover.dm", "read", ("im:read",), provider_token_types=("user",)),
        CapabilitySpec("conversations.discover.group_dm", "read", ("mpim:read",), provider_token_types=("user",)),
        CapabilitySpec("messages.history.dm", "read", ("im:history",), provider_token_types=("user",)),
        CapabilitySpec("messages.history.group_dm", "read", ("mpim:history",), provider_token_types=("user",)),
        CapabilitySpec("messages.threads.public", "read", ("channels:history",)),
        CapabilitySpec("messages.threads.private", "read", ("groups:history",)),
        CapabilitySpec("messages.threads.dm", "read", ("im:history",), provider_token_types=("user",)),
        CapabilitySpec("messages.threads.group_dm", "read", ("mpim:history",), provider_token_types=("user",)),
        CapabilitySpec("messages.publish", "write", ("chat:write",), True),
        CapabilitySpec("messages.update", "write", ("chat:write",), True),
        CapabilitySpec("messages.delete", "admin", ("chat:write",), True),
        CapabilitySpec("files.read", "read", ("files:read",)),
        CapabilitySpec("files.upload_external", "write", ("files:write",), True),
        CapabilitySpec("files.delete", "admin", ("files:write",), True),
        CapabilitySpec("canvases.read", "read", ("canvases:read",)),
        CapabilitySpec("canvases.write", "write", ("canvases:write",), True),
        CapabilitySpec("canvases.delete", "admin", ("canvases:write",), True),
        CapabilitySpec("lists.read", "read", ("lists:read",), required_entitlements=("slack:workspace:lists",)),
        CapabilitySpec("lists.write", "write", ("lists:write",), True, required_entitlements=("slack:workspace:lists",)),
        CapabilitySpec("lists.delete", "admin", ("lists:write",), True, required_entitlements=("slack:workspace:lists",)),
        CapabilitySpec("reactions.read", "read", ("reactions:read",)),
        CapabilitySpec("reactions.write", "write", ("reactions:write",), True),
        CapabilitySpec("users.read", "read", ("users:read",)),
        CapabilitySpec("users.email.read", "read", ("users:read", "users:read.email")),
        CapabilitySpec("profiles.update.self", "write", ("users.profile:write",), True, provider_token_types=("user",)),
        CapabilitySpec("channels.read", "read", ("channels:read",)),
        CapabilitySpec("groups.read", "read", ("groups:read",)),
        CapabilitySpec("usergroups.read", "read", ("usergroups:read",)),
        CapabilitySpec("team.read", "read", ("team:read",)),
        CapabilitySpec("emoji.read", "read", ("emoji:read",)),
        CapabilitySpec("channels.invite", "admin", ("channels:write.invites",), True),
        CapabilitySpec("groups.invite", "admin", ("groups:write.invites",), True),
    )
    native_features = (
        ("slack.conversations.list.dm", "conversations.discover.dm"),
        ("slack.conversations.list.group_dm", "conversations.discover.group_dm"),
        ("slack.chat.postmessage", "messages.publish"),
        ("slack.conversations.history.public", "messages.history.public"),
        ("slack.conversations.history.private", "messages.history.private"),
        ("slack.conversations.history.dm", "messages.history.dm"),
        ("slack.conversations.history.groupdm", "messages.history.group_dm"),
        ("slack.conversations.replies.public", "messages.threads.public"),
        ("slack.conversations.replies.private", "messages.threads.private"),
        ("slack.conversations.replies.dm", "messages.threads.dm"),
        ("slack.conversations.replies.groupdm", "messages.threads.group_dm"),
        ("slack.files.info", "files.read"),
        ("slack.files.external_upload", "files.upload_external"),
        ("slack.canvases.getcontent", "canvases.read"),
        ("slack.canvases.edit", "canvases.write"),
        ("slack.slacklists.items.list", "lists.read"),
        ("slack.slacklists.items.create", "lists.write"),
        ("slack.reactions.get", "reactions.read"),
        ("slack.reactions.add", "reactions.write"),
        ("slack.users.info", "users.read"),
        ("slack.users.profile.set.self", "profiles.update.self"),
    )
    return ConnectorManifest(
        platform_id="slack",
        version="1.0.0",
        capabilities=capabilities,
        native_features=native_features,
    )


__all__ = ["build_slack_manifest"]
