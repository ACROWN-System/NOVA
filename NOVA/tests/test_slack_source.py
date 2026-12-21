import json
import unittest
from datetime import datetime, timezone
from urllib.parse import parse_qs

from NOVA.knowledge_intelligence import (
    AccessContext,
    SlackAPIError,
    SlackConversationRef,
    SlackPage,
    SlackSourceAdapter,
    SlackThreadRef,
    SQLiteKnowledgeStore,
    ingest_from_adapter,
)


NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class FakeSlackTransport:
    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.requests = []

    def get(self, method, params):
        self.requests.append((method, dict(params)))
        if not self.responses:
            return SlackPage({"ok": True, "messages": []}, {})
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def slack_message(ts="1797850000.000001", text="A useful project decision.", **extra):
    return {
        "type": "message",
        "ts": ts,
        "user": "U123ABC",
        "text": text,
        **extra,
    }


class SlackSourceAdapterTests(unittest.TestCase):
    def make_adapter(self, responses=None, **kwargs):
        options = {
            "oldest": "2026-12-20T00:00:00Z",
            "transport": FakeSlackTransport(responses),
            "granted_provider_scopes": ("channels:history",),
            "now_factory": lambda: NOW,
            "minimum_request_interval_seconds": 0,
            "verified_tier3": True,
        }
        options.update(kwargs)
        return SlackSourceAdapter(
            [SlackConversationRef("C123ABC456", "public_channel")],
            **options,
        )

    def test_reads_only_explicit_conversation_with_bounded_time_window(self):
        transport = FakeSlackTransport([
            SlackPage({"ok": True, "messages": [slack_message()]}, {})
        ])
        adapter = SlackSourceAdapter(
            [SlackConversationRef("C123ABC456", "public_channel")],
            oldest="2026-12-20T00:00:00Z",
            latest="2026-12-21T00:00:00Z",
            transport=transport,
            granted_provider_scopes=("channels:history",),
            max_requests_per_run=1,
            now_factory=lambda: NOW,
        )
        records = list(adapter.iter_records())
        self.assertEqual(len(records), 1)
        method, params = transport.requests[0]
        self.assertEqual(method, "conversations.history")
        self.assertEqual(params["channel"], "C123ABC456")
        self.assertEqual(params["oldest"], "1797724800.000000")
        self.assertEqual(params["latest"], "1797811200.000000")
        self.assertEqual(params["limit"], "15")
        self.assertEqual(records[0].required_scopes, ("owner:private",))
        self.assertEqual(records[0].source_platform, "slack")

    def test_default_adapter_does_not_discover_or_scan_workspace(self):
        with self.assertRaisesRegex(ValueError, "exact conversation or thread"):
            SlackSourceAdapter(
                [],
                oldest="2026-12-20T00:00:00Z",
                transport=FakeSlackTransport(),
                granted_provider_scopes=("channels:history",),
            )

    def test_requires_exact_provider_scope_for_each_channel_type(self):
        with self.assertRaisesRegex(PermissionError, "groups:history"):
            SlackSourceAdapter(
                [SlackConversationRef("G123ABC456", "private_channel")],
                oldest="2026-12-20T00:00:00Z",
                transport=FakeSlackTransport(),
                granted_provider_scopes=("channels:history",),
            )

    def test_rejects_mismatched_channel_id_type_and_duplicate_refs(self):
        with self.assertRaises(ValueError):
            SlackConversationRef("C123ABC456", "private_channel")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            SlackSourceAdapter(
                [
                    SlackConversationRef("C123ABC456", "public_channel"),
                    SlackConversationRef("C123ABC456", "public_channel"),
                ],
                oldest="2026-12-20T00:00:00Z",
                transport=FakeSlackTransport(),
                granted_provider_scopes=("channels:history",),
            )

    def test_message_content_is_bounded_hashed_and_private_by_default(self):
        body = "🙂" * 3000
        adapter = self.make_adapter([
            SlackPage({"ok": True, "messages": [slack_message(text=body)]}, {})
        ])
        record = next(adapter.iter_records())
        self.assertTrue(record.payload["text_truncated"])
        self.assertLessEqual(len(record.payload["text_excerpt"].encode("utf-8")), 1200)
        self.assertEqual(record.payload["text_byte_count"], len(body.encode("utf-8")))
        self.assertEqual(len(record.payload["text_sha256"]), 64)
        self.assertEqual(record.required_scopes, ("owner:private",))
        self.assertEqual(record.actor_ref, "slack:user:U123ABC")

    def test_edits_create_a_new_revision_and_preserve_the_previous_record(self):
        first = slack_message(text="Original")
        second = slack_message(text="Edited", edited={"user": "U123ABC", "ts": "1797850100.000000"})
        store = SQLiteKnowledgeStore()
        self.addCleanup(store.close)

        first_adapter = self.make_adapter([SlackPage({"ok": True, "messages": [first]}, {})])
        first_result = ingest_from_adapter(first_adapter, store)
        self.assertEqual(first_result.inserted, 1)

        second_adapter = self.make_adapter([SlackPage({"ok": True, "messages": [second]}, {})])
        second_result = ingest_from_adapter(second_adapter, store)
        self.assertEqual(second_result.inserted, 1)
        self.assertEqual(second_result.relations_inserted, 1)

        access = AccessContext(frozenset({"owner:private"}))
        latest = store.find_latest_source_record("slack", "message:C123ABC456:1797850000.000001", access)
        self.assertIsNotNone(latest)
        self.assertIn("Edited", latest.payload["text_excerpt"])

    def test_thread_replies_link_to_parent(self):
        responses = [
            SlackPage({"ok": True, "messages": [slack_message()]}, {}),
            SlackPage(
                {
                    "ok": True,
                    "messages": [
                        slack_message(),
                        slack_message(ts="1797850001.000001", text="A reply.", thread_ts="1797850000.000001"),
                    ],
                },
                {},
            ),
        ]
        transport = FakeSlackTransport(responses)
        adapter = SlackSourceAdapter(
            [SlackConversationRef("C123ABC456", "public_channel")],
            oldest="2026-12-20T00:00:00Z",
            threads=[SlackThreadRef("C123ABC456", "1797850000.000001")],
            transport=transport,
            granted_provider_scopes=("channels:history",),
            max_requests_per_run=2,
            now_factory=lambda: NOW,
            minimum_request_interval_seconds=0,
            verified_tier3=True,
        )
        store = SQLiteKnowledgeStore()
        self.addCleanup(store.close)
        result = ingest_from_adapter(adapter, store)
        self.assertEqual(result.relations_inserted, 1)
        access = AccessContext(frozenset({"owner:private"}))
        hits = store.search("useful project decision", access, relation_depth=1, limit=5)
        self.assertIn("message:C123ABC456:1797850001.000001", {hit.record.source_id for hit in hits})

    def test_request_budget_and_checkpoint_resume_are_bounded(self):
        responses = [
            SlackPage(
                {"ok": True, "messages": [slack_message()], "response_metadata": {"next_cursor": "cursor-2"}},
                {},
            ),
            SlackPage({"ok": True, "messages": [slack_message(ts="1797850002.000001")]}, {}),
        ]
        transport = FakeSlackTransport(responses)
        adapter = self.make_adapter()
        adapter.transport = transport
        first = list(adapter.iter_records())
        self.assertEqual(len(first), 1)
        self.assertFalse(adapter.complete_scan)
        saved = adapter.checkpoint_after
        checkpoint = json.loads(saved)
        self.assertIn("history:C123ABC456", checkpoint["cursors"])

        second = SlackSourceAdapter(
            [SlackConversationRef("C123ABC456", "public_channel")],
            oldest="2026-12-20T00:00:00Z",
            transport=transport,
            granted_provider_scopes=("channels:history",),
            max_requests_per_run=1,
            now_factory=lambda: NOW,
            minimum_request_interval_seconds=0,
            verified_tier3=True,
        )
        records = list(second.iter_records(saved))
        self.assertTrue(second.complete_scan)
        self.assertEqual(transport.requests[-1][1]["cursor"], "cursor-2")
        self.assertEqual(len(records), 1)

    def test_invalid_cursor_restarts_same_bounded_window_once(self):
        transport = FakeSlackTransport([
            SlackAPIError("invalid_cursor"),
            SlackPage({"ok": True, "messages": []}, {}),
        ])
        adapter = self.make_adapter(max_requests_per_run=2)
        adapter.transport = transport
        list(adapter.iter_records(
            json.dumps({
                "schema_version": 1,
                "resource_fingerprint": adapter._resource_fingerprint,
                "completed": [],
                "cursors": {"history:C123ABC456": "stale-cursor"},
            })
        ))
        self.assertEqual(transport.requests[1][1].get("cursor"), None)

    def test_rate_limit_is_not_retried_or_checkpointed(self):
        adapter = self.make_adapter([
            SlackAPIError("ratelimited", status=429, retry_after="60")
        ], max_requests_per_run=5)
        with self.assertRaises(SlackAPIError) as caught:
            list(adapter.iter_records())
        self.assertEqual(caught.exception.retry_after, "60")
        self.assertIsNotNone(adapter.checkpoint_after)
        saved = json.loads(adapter.checkpoint_after)
        self.assertIsNotNone(saved["last_request_at"])
        self.assertEqual(len(adapter.transport.requests), 1)

    def test_checkpoint_rejects_changed_allowlist_duplicate_keys_and_oversize(self):
        adapter = self.make_adapter()
        duplicate = (
            '{"schema_version":1,"schema_version":1,'
            f'"resource_fingerprint":"{adapter._resource_fingerprint}",'
            '"completed":[],"cursors":{}}'
        )
        with self.assertRaisesRegex(ValueError, "duplicate"):
            list(adapter.iter_records(duplicate))
        changed = json.dumps({
            "schema_version": 1,
            "resource_fingerprint": "different",
            "completed": [],
            "cursors": {},
        })
        with self.assertRaisesRegex(ValueError, "does not match"):
            list(adapter.iter_records(changed))
        with self.assertRaisesRegex(ValueError, "byte limit"):
            adapter._parse_checkpoint(" " * (33 * 1024))


    def test_private_dm_and_group_thread_use_their_matching_provider_scope(self):
        with self.assertRaisesRegex(PermissionError, "im:history"):
            SlackSourceAdapter(
                [],
                oldest="2026-12-20T00:00:00Z",
                threads=[SlackThreadRef("D123ABC456", "1797850000.000001", "im")],
                transport=FakeSlackTransport(),
                granted_provider_scopes=("channels:history",),
            )
        adapter = SlackSourceAdapter(
            [],
            oldest="2026-12-20T00:00:00Z",
            threads=[SlackThreadRef("D123ABC456", "1797850000.000001", "im")],
            transport=FakeSlackTransport(),
            granted_provider_scopes=("im:history",),
        )
        self.assertEqual(adapter.threads[0].provider_scope, "im:history")

    def test_checkpoint_rejects_unhashable_completed_items(self):
        adapter = self.make_adapter()
        malformed = json.dumps({
            "schema_version": 1,
            "resource_fingerprint": adapter._resource_fingerprint,
            "completed": [{}],
            "cursors": {},
        })
        with self.assertRaisesRegex(ValueError, "completed stream"):
            list(adapter.iter_records(malformed))


    def test_unlisted_and_verified_tier3_rate_limits_are_explicit(self):
        with self.assertRaisesRegex(ValueError, "page_size must be between 1 and 15"):
            SlackSourceAdapter(
                [SlackConversationRef("C123ABC456", "public_channel")],
                oldest="2026-12-20T00:00:00Z",
                transport=FakeSlackTransport(),
                granted_provider_scopes=("channels:history",),
                page_size=16,
            )
        with self.assertRaisesRegex(ValueError, "at least 60 seconds"):
            SlackSourceAdapter(
                [SlackConversationRef("C123ABC456", "public_channel")],
                oldest="2026-12-20T00:00:00Z",
                transport=FakeSlackTransport(),
                granted_provider_scopes=("channels:history",),
                minimum_request_interval_seconds=0,
            )
        tier3 = SlackSourceAdapter(
            [SlackConversationRef("C123ABC456", "public_channel")],
            oldest="2026-12-20T00:00:00Z",
            transport=FakeSlackTransport(),
            granted_provider_scopes=("channels:history",),
            page_size=999,
            minimum_request_interval_seconds=0,
            verified_tier3=True,
        )
        self.assertEqual(tier3.page_size, 999)
        self.assertEqual(tier3.minimum_request_interval_seconds, 0)

    def test_persisted_cooldown_prevents_fast_retries_across_invocations(self):
        first_transport = FakeSlackTransport([
            SlackPage(
                {"ok": True, "messages": [], "response_metadata": {"next_cursor": "cursor-2"}},
                {},
            )
        ])
        first = SlackSourceAdapter(
            [SlackConversationRef("C123ABC456", "public_channel")],
            oldest="2026-12-20T00:00:00Z",
            transport=first_transport,
            granted_provider_scopes=("channels:history",),
            now_factory=lambda: NOW,
            minimum_request_interval_seconds=60,
        )
        list(first.iter_records())
        self.assertFalse(first.complete_scan)

        second_transport = FakeSlackTransport([
            SlackPage({"ok": True, "messages": []}, {})
        ])
        second = SlackSourceAdapter(
            [SlackConversationRef("C123ABC456", "public_channel")],
            oldest="2026-12-20T00:00:00Z",
            transport=second_transport,
            granted_provider_scopes=("channels:history",),
            now_factory=lambda: NOW,
            minimum_request_interval_seconds=60,
        )
        with self.assertRaisesRegex(RuntimeError, "cooldown"):
            list(second.iter_records(first.checkpoint_after))
        self.assertEqual(second_transport.requests, [])

        later = datetime(2026, 12, 21, 12, 1, 1, tzinfo=timezone.utc)
        third_transport = FakeSlackTransport([
            SlackPage({"ok": True, "messages": []}, {})
        ])
        third = SlackSourceAdapter(
            [SlackConversationRef("C123ABC456", "public_channel")],
            oldest="2026-12-20T00:00:00Z",
            transport=third_transport,
            granted_provider_scopes=("channels:history",),
            now_factory=lambda: later,
            minimum_request_interval_seconds=60,
        )
        list(third.iter_records(first.checkpoint_after))
        self.assertEqual(len(third_transport.requests), 1)

    def test_invalid_window_and_empty_provider_scope_rejected(self):
        for oldest in ("", "2026-12-20T00:00:00", "0"):
            with self.subTest(oldest=oldest), self.assertRaises(ValueError):
                self.make_adapter(oldest=oldest)
        with self.assertRaises(ValueError):
            SlackSourceAdapter(
                [SlackConversationRef("C123ABC456", "public_channel")],
                oldest="2026-12-20T00:00:00Z",
                transport=FakeSlackTransport(),
                granted_provider_scopes=(),
            )


if __name__ == "__main__":
    unittest.main()
