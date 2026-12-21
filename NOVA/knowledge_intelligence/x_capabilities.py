"""Cost-gated X API capability catalog.

This file describes provider capabilities only. It does not call X, create an
app, obtain OAuth tokens, or grant access. Every capability requires both an
explicit NOVA billing approval and independent verification that X API credits
are available. Provider OAuth scopes and exact resource allowlists remain
separate authorization requirements.
"""
from __future__ import annotations

from .connectors import CapabilitySpec, ConnectorManifest


_BILLING_GATES = (
    "x:api:billing-approved",
    "x:api:credits-available-verified",
    "x:api:spend-limit-verified",
)


def _capability(
    name: str,
    category: str,
    scopes: tuple[str, ...],
    *,
    confirmation: bool = False,
    token_types: tuple[str, ...] = (),
    requirements: tuple[str, ...] = (),
) -> CapabilitySpec:
    """Build one capability with the mandatory two-part cost gate."""
    return CapabilitySpec(
        name=name,
        category=category,
        provider_scopes=scopes,
        requires_confirmation=confirmation,
        provider_token_types=token_types,
        required_entitlements=_BILLING_GATES,
        provider_requirements=requirements,
    )


def build_x_manifest() -> ConnectorManifest:
    """Return X's reviewed capability catalog, disabled until explicit billing gates pass.

    Token type values used here are NOVA classifications: 'app' means an X
    app-only bearer token for public data; 'user' means OAuth 2.0 user context.
    Direct-message operations always require user context.
    """
    capabilities = (
        _capability(
            "account.profile.read", "read", ("users.read",),
            token_types=("user",),
        ),
        _capability(
            "posts.search.recent", "read", ("tweet.read", "users.read"),
            token_types=("app", "user"),
        ),
        _capability(
            "posts.user_timeline.read", "read", ("tweet.read", "users.read"),
            token_types=("user",),
        ),
        _capability(
            "posts.mentions.read", "read", ("tweet.read", "users.read"),
            token_types=("user",),
        ),
        _capability(
            "posts.publish", "write", ("tweet.write",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "posts.delete", "admin", ("tweet.write",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "posts.hide_reply", "write", ("tweet.moderate.write",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "dms.events.read", "read", ("dm.read",),
            token_types=("user",),
        ),
        _capability(
            "dms.conversation.events.read", "read", ("dm.read",),
            token_types=("user",),
        ),
        _capability(
            "dms.media.read", "read", ("dm.read",),
            token_types=("user",),
        ),
        _capability(
            "dms.send", "write", ("dm.write",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "dms.conversation.create", "write", ("dm.write",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "dms.events.delete", "admin", ("dm.write",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "activity.dm_subscriptions.read", "read", ("dm.read",),
            token_types=("user",),
        ),
        _capability(
            "activity.dm_subscriptions.manage", "admin", ("dm.read",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "follows.read", "read", ("follows.read",),
            token_types=("user",),
        ),
        _capability(
            "follows.manage", "write", ("follows.write",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "likes.read", "read", ("like.read",),
            token_types=("user",),
        ),
        _capability(
            "likes.manage", "write", ("like.write",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "lists.read", "read", ("list.read", "tweet.read", "users.read"),
            token_types=("user",),
        ),
        _capability(
            "lists.manage", "write", ("list.write",),
            confirmation=True, token_types=("user",),
        ),
        _capability(
            "bookmarks.read", "read", ("bookmark.read",),
            token_types=("user",),
        ),
        _capability(
            "bookmarks.manage", "write", ("bookmark.write",),
            confirmation=True, token_types=("user",),
        ),
    )
    native_features = (
        ("x.api.v2.account.profile", "account.profile.read"),
        ("x.api.v2.posts.search_recent", "posts.search.recent"),
        ("x.api.v2.users.get_posts", "posts.user_timeline.read"),
        ("x.api.v2.users.get_mentions", "posts.mentions.read"),
        ("x.api.v2.posts.create", "posts.publish"),
        ("x.api.v2.posts.delete", "posts.delete"),
        ("x.api.v2.posts.hide_reply", "posts.hide_reply"),
        ("x.api.v2.dm_events.list", "dms.events.read"),
        ("x.api.v2.dm_conversation_events.list", "dms.conversation.events.read"),
        ("x.api.v2.dm_media.download", "dms.media.read"),
        ("x.api.v2.dm.send", "dms.send"),
        ("x.api.v2.dm_conversation.create", "dms.conversation.create"),
        ("x.api.v2.dm_events.delete", "dms.events.delete"),
        ("x.api.activity.dm_subscriptions.list", "activity.dm_subscriptions.read"),
        ("x.api.activity.dm_subscriptions.manage", "activity.dm_subscriptions.manage"),
        ("x.api.v2.follows.read", "follows.read"),
        ("x.api.v2.follows.manage", "follows.manage"),
        ("x.api.v2.likes.read", "likes.read"),
        ("x.api.v2.likes.manage", "likes.manage"),
        ("x.api.v2.lists.read", "lists.read"),
        ("x.api.v2.lists.manage", "lists.manage"),
        ("x.api.v2.bookmarks.read", "bookmarks.read"),
        ("x.api.v2.bookmarks.manage", "bookmarks.manage"),
    )
    return ConnectorManifest(
        platform_id="x",
        version="1.0.0",
        capabilities=capabilities,
        native_features=native_features,
    )


__all__ = ["build_x_manifest"]
