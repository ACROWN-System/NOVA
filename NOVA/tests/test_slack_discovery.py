import unittest

from NOVA.knowledge_intelligence.slack_discovery import discover_direct_conversations
from NOVA.knowledge_intelligence.slack_source import SlackPage


class FakeTransport:
    token_type = "user"

    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def get(self, method, params):
        self.calls.append((method, dict(params)))
        return SlackPage(self.payload, {})


class SlackDiscoveryTests(unittest.TestCase):
    def test_lists_only_explicit_dm_types_and_returns_metadata_not_messages(self):
        transport = FakeTransport({
            "ok": True,
            "channels": [
                {"id": "D123ABC456", "is_im": True, "user": "U123ABC456", "is_archived": False},
                {"id": "G123ABC456", "is_mpim": True, "name": "mpdm-a-b", "num_members": 3},
                {"id": "C123ABC456", "is_channel": True, "name": "general"},
            ],
            "response_metadata": {"next_cursor": "next_cursor_123"},
        })
        result = discover_direct_conversations(
            transport, {"im:read", "mpim:read"}, limit=10,
        )
        self.assertEqual([item.conversation_id for item in result.conversations],
                         ["D123ABC456", "G123ABC456"])
        self.assertFalse(result.complete)
        self.assertEqual(result.next_cursor, "next_cursor_123")
        self.assertEqual(transport.calls, [("conversations.list", {
            "types": "im,mpim", "exclude_archived": "true", "limit": "10",
        })])
        self.assertFalse(hasattr(result.conversations[0], "messages"))

    def test_single_dm_mode_needs_only_im_read_and_omits_mpim(self):
        transport = FakeTransport({
            "ok": True,
            "channels": [{"id": "D123ABC456", "is_im": True}],
        })
        result = discover_direct_conversations(
            transport, {"im:read"}, include_group_dms=False,
        )
        self.assertEqual(len(result.conversations), 1)
        self.assertEqual(transport.calls[0][1]["types"], "im")

    def test_rejects_bot_token_for_user_dm_discovery(self):
        transport = FakeTransport({"ok": True, "channels": []})
        transport.token_type = "bot"
        with self.assertRaisesRegex(PermissionError, "user token"):
            discover_direct_conversations(transport, {"im:read", "mpim:read"})

    def test_rejects_missing_scope_invalid_ids_and_oversized_pages(self):
        transport = FakeTransport({"ok": True, "channels": []})
        with self.assertRaisesRegex(PermissionError, "im:read"):
            discover_direct_conversations(transport, {"mpim:read"})
        transport.payload = {"ok": True, "channels": [{"id": "U123ABC456", "is_im": True}]}
        with self.assertRaisesRegex(ValueError, "invalid conversation ID"):
            discover_direct_conversations(transport, {"im:read", "mpim:read"})
        transport.payload = {"ok": True, "channels": [{}] * 2}
        with self.assertRaisesRegex(ValueError, "invalid channel list"):
            discover_direct_conversations(transport, {"im:read", "mpim:read"}, limit=1)

    def test_rejects_duplicate_conversations_and_malformed_cursor(self):
        transport = FakeTransport({
            "ok": True,
            "channels": [
                {"id": "D123ABC456", "is_im": True},
                {"id": "D123ABC456", "is_im": True},
            ],
        })
        with self.assertRaisesRegex(ValueError, "duplicate"):
            discover_direct_conversations(transport, {"im:read"}, include_group_dms=False)
        transport.payload = {"ok": True, "channels": [], "response_metadata": {"next_cursor": "bad cursor"}}
        with self.assertRaisesRegex(ValueError, "pagination cursor"):
            discover_direct_conversations(transport, {"im:read"}, include_group_dms=False)


if __name__ == "__main__":
    unittest.main()
