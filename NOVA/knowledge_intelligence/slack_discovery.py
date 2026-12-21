"""Bounded, read-only discovery of direct-message conversation references.

This deliberately returns conversation metadata only. It does not read message
history, enumerate workspace channels, join conversations, or import anything.
A user must select exact D/IM or G/MPIM references for a separate import step.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any, Mapping

from .records import AccessContext
from .slack_source import SlackTransport

MAX_DISCOVERY_LIMIT = 100
_CONVERSATION_ID_RE = re.compile(r"^[DG][A-Z0-9]{5,31}$")
_CURSOR_RE = re.compile(r"^[A-Za-z0-9_+/=-]{1,4096}$")


@dataclass(frozen=True)
class SlackConversationSummary:
    conversation_id: str
    conversation_type: str
    name: str | None = None
    user_id: str | None = None
    is_archived: bool = False
    is_member: bool | None = None
    num_members: int | None = None


@dataclass(frozen=True)
class SlackDiscoveryResult:
    conversations: tuple[SlackConversationSummary, ...]
    next_cursor: str | None
    complete: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "conversations": [asdict(item) for item in self.conversations],
            "next_cursor": self.next_cursor,
            "complete": self.complete,
        }


def discover_direct_conversations(
    transport: SlackTransport,
    granted_provider_scopes: tuple[str, ...] | list[str] | set[str],
    *,
    include_group_dms: bool = True,
    limit: int = 100,
    cursor: str | None = None,
) -> SlackDiscoveryResult:
    """List one bounded page of DMs/MPIMs; the next cursor is returned, not auto-followed."""
    if not hasattr(transport, "get"):
        raise TypeError("transport must implement get(method, params).")
    token_type = getattr(transport, "token_type", None)
    if token_type != "user":
        raise PermissionError(
            "DM discovery requires a Slack user token (xoxp-...) so results reflect "
            "the authorised user's conversations, not only bot membership."
        )
    if not isinstance(include_group_dms, bool):
        raise ValueError("include_group_dms must be a boolean.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_DISCOVERY_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_DISCOVERY_LIMIT}.")
    if cursor is not None and (
        not isinstance(cursor, str) or not _CURSOR_RE.fullmatch(cursor)
    ):
        raise ValueError("cursor is invalid.")

    scopes = AccessContext(frozenset(granted_provider_scopes)).granted_scopes
    required = {"im:read"}
    if include_group_dms:
        required.add("mpim:read")
    missing = required - scopes
    if missing:
        raise PermissionError(
            "Slack DM discovery is missing provider scope(s): " + ", ".join(sorted(missing))
        )

    params = {
        "types": "im,mpim" if include_group_dms else "im",
        "exclude_archived": "true",
        "limit": str(limit),
    }
    if cursor is not None:
        params["cursor"] = cursor
    page = transport.get("conversations.list", params)
    channels = page.payload.get("channels")
    if not isinstance(channels, list) or len(channels) > limit:
        raise ValueError("Slack conversation discovery returned an invalid channel list.")

    found: list[SlackConversationSummary] = []
    seen: set[str] = set()
    for channel in channels:
        if not isinstance(channel, Mapping):
            raise ValueError("Slack conversation discovery returned an invalid entry.")
        is_im = channel.get("is_im") is True
        is_mpim = channel.get("is_mpim") is True
        if is_im == is_mpim:
            # Ignore unrelated entries; the request explicitly asked Slack for IM/MPIM.
            continue
        conversation_type = "im" if is_im else "mpim"
        if conversation_type == "mpim" and not include_group_dms:
            continue
        conversation_id = channel.get("id")
        expected_prefix = "D" if is_im else "G"
        if (
            not isinstance(conversation_id, str)
            or not _CONVERSATION_ID_RE.fullmatch(conversation_id)
            or not conversation_id.startswith(expected_prefix)
        ):
            raise ValueError("Slack conversation discovery returned an invalid conversation ID.")
        if conversation_id in seen:
            raise ValueError("Slack conversation discovery returned a duplicate conversation ID.")
        seen.add(conversation_id)

        name = channel.get("name")
        if name is not None and (not isinstance(name, str) or len(name) > 255):
            raise ValueError("Slack conversation discovery returned an invalid conversation name.")
        user_id = channel.get("user")
        if user_id is not None and (
            not isinstance(user_id, str) or not re.fullmatch(r"[UW][A-Z0-9]{5,31}", user_id)
        ):
            raise ValueError("Slack conversation discovery returned an invalid DM participant.")
        archived = channel.get("is_archived", False)
        member = channel.get("is_member")
        if not isinstance(archived, bool) or (member is not None and not isinstance(member, bool)):
            raise ValueError("Slack conversation discovery returned invalid status flags.")
        members = channel.get("num_members")
        if members is not None and (
            isinstance(members, bool) or not isinstance(members, int) or not 1 <= members <= 100000
        ):
            raise ValueError("Slack conversation discovery returned an invalid member count.")
        found.append(SlackConversationSummary(
            conversation_id=conversation_id,
            conversation_type=conversation_type,
            name=name,
            user_id=user_id,
            is_archived=archived,
            is_member=member,
            num_members=members,
        ))

    metadata = page.payload.get("response_metadata") or {}
    if not isinstance(metadata, Mapping):
        raise ValueError("Slack conversation discovery returned invalid pagination metadata.")
    next_cursor = metadata.get("next_cursor") or None
    if next_cursor is not None and (
        not isinstance(next_cursor, str) or not _CURSOR_RE.fullmatch(next_cursor)
    ):
        raise ValueError("Slack conversation discovery returned an invalid pagination cursor.")
    return SlackDiscoveryResult(
        conversations=tuple(sorted(found, key=lambda item: (item.conversation_type, item.conversation_id))),
        next_cursor=next_cursor,
        complete=next_cursor is None,
    )


__all__ = [
    "SlackConversationSummary",
    "SlackDiscoveryResult",
    "discover_direct_conversations",
]
