import hashlib
import hmac
import json
import unittest

from NOVA.knowledge_intelligence import (
    SlackConversationRef,
    SlackEventConsumer,
    SlackEventError,
    SlackEventReceiver,
    SlackSourceAdapter,
    SlackPage,
    SQLiteKnowledgeStore,
)


SECRET = "event-consumer-test-secret"
NOW = 1_797_850_000


class NoNetworkSlackTransport:
    def get(self, method, params):
        raise AssertionError("event consumer must not call Slack history endpoints")


def signed(payload, timestamp=NOW):
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    signature = "v0=" + hmac.new(
        SECRET.encode("utf-8"),
        f"v0:{timestamp}:".encode("ascii") + raw,
        hashlib.sha256,
    ).hexdigest()
    return raw, {
        "X-Slack-Request-Timestamp": str(timestamp),
        "X-Slack-Signature": signature,
    }


def event_payload(event_id, event, team_id="T123ABC"):
    return {
        "type": "event_callback",
        "team_id": team_id,
        "event_id": event_id,
        "event_time": NOW,
        "event": event,
    }


class SlackEventConsumerTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteKnowledgeStore()
        self.receiver = SlackEventReceiver(
            SECRET,
            allowed_team_ids=("T123ABC",),
            conversations=(SlackConversationRef("C123ABC456", "public_channel"),),
            now_factory=lambda: NOW,
        )
        self.adapter = SlackSourceAdapter(
            (SlackConversationRef("C123ABC456", "public_channel"),),
            oldest="2026-12-20T00:00:00Z",
            transport=NoNetworkSlackTransport(),
            granted_provider_scopes=("channels:history",),
            minimum_request_interval_seconds=0,
            verified_tier3=True,
            now_factory=lambda: __import__("datetime").datetime.fromtimestamp(NOW, __import__("datetime").timezone.utc),
        )
        self.consumer = SlackEventConsumer(self.receiver, self.adapter, self.store)

    def tearDown(self):
        self.store.close()

    def message_event(self, event_id, text, subtype=None, edited_ts=None):
        message = {
            "ts": "1797850000.000001",
            "user": "U123ABC",
            "text": text,
        }
        if edited_ts:
            message["edited"] = {"user": "U123ABC", "ts": edited_ts}
        event = {
            "type": "message",
            "channel": "C123ABC456",
        }
        if subtype:
            event["subtype"] = subtype
            event["message"] = message
        else:
            event.update(message)
        return signed(event_payload(event_id, event))

    def test_message_then_edit_then_delete_persists_and_purges_all_revisions(self):
        raw, headers = self.message_event("EvNew001", "sensitive original Slack body")
        created = self.consumer.handle(raw, headers)
        self.assertTrue(created.record_inserted)
        self.assertEqual(created.relations_inserted, 0)

        duplicate = self.consumer.handle(raw, headers)
        self.assertTrue(duplicate.duplicate)

        raw_edit, headers_edit = self.message_event(
            "EvEdit001", "sensitive edited Slack body",
            subtype="message_changed", edited_ts="1797850100.000000",
        )
        edited = self.consumer.handle(raw_edit, headers_edit)
        self.assertTrue(edited.record_inserted)
        self.assertEqual(edited.relations_inserted, 1)

        access = __import__(
            "NOVA.knowledge_intelligence", fromlist=["AccessContext"]
        ).AccessContext(frozenset({"owner:private"}))
        before_delete = self.store.search(
            "sensitive edited Slack body", access, limit=5
        )
        self.assertTrue(before_delete)
        self.assertEqual(
            self.store._db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 2
        )

        delete_payload = event_payload(
            "EvDelete001",
            {
                "type": "message",
                "subtype": "message_deleted",
                "channel": "C123ABC456",
                "deleted_ts": "1797850000.000001",
                "previous_message": {"text": "this body must never enter the tombstone"},
            },
        )
        raw_delete, headers_delete = signed(delete_payload)
        deleted = self.consumer.handle(raw_delete, headers_delete)
        self.assertEqual(deleted.deleted_records, 2)
        self.assertTrue(self.store.has_source_tombstone(
            "slack", "message:C123ABC456:1797850000.000001"
        ))
        self.assertFalse(self.store.search("sensitive original Slack body", access))
        self.assertFalse(self.store.search("sensitive edited Slack body", access))
        self.assertEqual(self.store._db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)

        duplicate_delete = self.consumer.handle(raw_delete, headers_delete)
        self.assertTrue(duplicate_delete.duplicate)
        self.assertEqual(duplicate_delete.deleted_records, 0)

    def test_history_or_delayed_message_event_cannot_resurrect_deleted_source(self):
        delete_payload = event_payload(
            "EvDelete002",
            {
                "type": "message",
                "subtype": "message_deleted",
                "channel": "C123ABC456",
                "deleted_ts": "1797850000.000001",
            },
        )
        raw_delete, headers_delete = signed(delete_payload)
        self.consumer.handle(raw_delete, headers_delete)

        raw_message, headers_message = self.message_event(
            "EvLateMessage001", "message delivered after deletion"
        )
        result = self.consumer.handle(raw_message, headers_message)
        self.assertFalse(result.record_inserted)
        self.assertEqual(self.store._db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)

    def test_tampered_or_unallowlisted_event_never_reaches_the_store(self):
        raw, headers = self.message_event("EvTampered001", "body must not be ingested")
        with self.assertRaises(PermissionError):
            self.consumer.handle(raw + b" ", headers)
        self.assertEqual(self.store._db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)
        self.assertFalse(self.store.has_source_event("slack", "EvTampered001"))

        payload = event_payload(
            "EvWrongTeam001",
            {
                "type": "message",
                "channel": "C123ABC456",
                "ts": "1797850000.000001",
                "user": "U123ABC",
                "text": "unapproved team message",
            },
            team_id="T999999",
        )
        raw_wrong, headers_wrong = signed(payload)
        with self.assertRaises(SlackEventError):
            self.consumer.handle(raw_wrong, headers_wrong)
        self.assertEqual(self.store._db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
