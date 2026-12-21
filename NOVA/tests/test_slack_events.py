import hashlib
import hmac
import json
import unittest

from NOVA.knowledge_intelligence import SlackConversationRef
from NOVA.knowledge_intelligence.slack_events import (
    SlackEventError,
    SlackEventReceiver,
    SlackSignatureError,
    verify_slack_signature,
)


SECRET = "example-signing-secret"
NOW = 1_797_850_000


def signed_request(payload, *, timestamp=NOW, secret=SECRET, headers_case="normal"):
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    base = f"v0:{timestamp}:".encode("ascii") + raw
    signature = "v0=" + hmac.new(secret.encode("utf-8"), base, hashlib.sha256).hexdigest()
    if headers_case == "mixed":
        headers = {
            "x-slack-request-timestamp": str(timestamp),
            "X-Slack-Signature": signature,
        }
    else:
        headers = {
            "X-Slack-Request-Timestamp": str(timestamp),
            "X-Slack-Signature": signature,
        }
    return raw, headers


class SlackEventReceiverTests(unittest.TestCase):
    def make_receiver(self, **kwargs):
        options = {
            "allowed_team_ids": ("T123ABC",),
            "conversations": (
                SlackConversationRef("C123ABC456", "public_channel"),
                SlackConversationRef("D123ABC456", "im"),
            ),
            "now_factory": lambda: NOW,
        }
        options.update(kwargs)
        return SlackEventReceiver(SECRET, **options)

    def test_verifies_signature_from_original_raw_body_and_header_names_are_case_insensitive(self):
        payload = {"type": "url_verification", "team_id": "T123ABC", "challenge": "challenge-1"}
        raw, headers = signed_request(payload, headers_case="mixed")
        verified_at = verify_slack_signature(raw, headers, SECRET, now_epoch=NOW)
        self.assertEqual(verified_at, NOW)
        delivery = self.make_receiver().verify(raw, headers)
        self.assertEqual(delivery.kind, "url_verification")
        self.assertEqual(delivery.challenge, "challenge-1")
        self.assertEqual(delivery.team_id, "T123ABC")

    def test_rejects_wrong_secret_tampered_body_and_stale_timestamp(self):
        payload = {"type": "url_verification", "team_id": "T123ABC", "challenge": "challenge-1"}
        raw, headers = signed_request(payload)
        with self.assertRaises(SlackSignatureError):
            verify_slack_signature(raw, headers, "wrong-secret", now_epoch=NOW)
        with self.assertRaises(SlackSignatureError):
            verify_slack_signature(raw + b" ", headers, SECRET, now_epoch=NOW)
        stale_raw, stale_headers = signed_request(payload, timestamp=NOW - 301)
        with self.assertRaisesRegex(SlackSignatureError, "replay-protection"):
            verify_slack_signature(stale_raw, stale_headers, SECRET, now_epoch=NOW)

    def test_rejects_missing_signature_malformed_timestamp_and_oversized_body(self):
        raw, headers = signed_request({"type": "url_verification", "team_id": "T123ABC", "challenge": "x"})
        with self.assertRaises(SlackSignatureError):
            verify_slack_signature(raw, {}, SECRET, now_epoch=NOW)
        with self.assertRaises(SlackSignatureError):
            verify_slack_signature(raw, {**headers, "X-Slack-Request-Timestamp": "not-a-timestamp"}, SECRET, now_epoch=NOW)
        receiver = self.make_receiver(max_body_bytes=1024)
        oversized = b"x" * 1025
        with self.assertRaises(SlackSignatureError):
            receiver.verify(oversized, headers)

    def test_rejects_duplicate_json_keys_after_signature_verification(self):
        raw = (
            b'{"type":"event_callback","team_id":"T123ABC","team_id":"T999999",'
            b'"event_id":"Ev123","event_time":1797850000,"event":{"type":"message"}}'
        )
        timestamp = str(NOW)
        signature = "v0=" + hmac.new(
            SECRET.encode(), f"v0:{timestamp}:".encode() + raw, hashlib.sha256
        ).hexdigest()
        with self.assertRaisesRegex(SlackEventError, "duplicate"):
            self.make_receiver().verify(
                raw,
                {
                    "X-Slack-Request-Timestamp": timestamp,
                    "X-Slack-Signature": signature,
                },
            )

    def test_normalizes_allowlisted_new_message_event_without_losing_message_reference(self):
        payload = {
            "type": "event_callback",
            "team_id": "T123ABC",
            "event_id": "EvMessage001",
            "event_time": NOW,
            "event": {
                "type": "message",
                "channel": "C123ABC456",
                "ts": "1797850000.000001",
                "user": "U123ABC",
                "text": "A useful project decision.",
            },
        }
        raw, headers = signed_request(payload)
        delivery = self.make_receiver().verify(raw, headers)
        self.assertEqual(delivery.kind, "message")
        self.assertEqual(delivery.event_id, "EvMessage001")
        self.assertEqual(delivery.conversation_id, "C123ABC456")
        self.assertEqual(delivery.message_ts, "1797850000.000001")
        self.assertEqual(delivery.actor_id, "U123ABC")
        self.assertEqual(delivery.message["text"], "A useful project decision.")

    def test_normalizes_message_changed_as_a_new_source_revision_input(self):
        payload = {
            "type": "event_callback",
            "team_id": "T123ABC",
            "event_id": "EvChanged001",
            "event_time": NOW,
            "event": {
                "type": "message",
                "subtype": "message_changed",
                "channel": "C123ABC456",
                "message": {
                    "ts": "1797850000.000001",
                    "user": "U123ABC",
                    "text": "Updated decision.",
                    "edited": {"ts": "1797850100.000000"},
                },
            },
        }
        raw, headers = signed_request(payload)
        delivery = self.make_receiver().verify(raw, headers)
        self.assertEqual(delivery.kind, "message_changed")
        self.assertEqual(delivery.message["text"], "Updated decision.")
        self.assertEqual(delivery.message_ts, "1797850000.000001")

    def test_message_deleted_event_does_not_return_previous_message_body(self):
        payload = {
            "type": "event_callback",
            "team_id": "T123ABC",
            "event_id": "EvDeleted001",
            "event_time": NOW,
            "event": {
                "type": "message",
                "subtype": "message_deleted",
                "channel": "C123ABC456",
                "deleted_ts": "1797850000.000001",
                "previous_message": {"text": "Private content must not be retained."},
            },
        }
        raw, headers = signed_request(payload)
        delivery = self.make_receiver().verify(raw, headers)
        self.assertEqual(delivery.kind, "message_deleted")
        self.assertEqual(delivery.message_ts, "1797850000.000001")
        self.assertIsNone(delivery.message)
        self.assertIsNone(delivery.message_json)

    def test_rejects_event_from_unlisted_team_conversation_or_event_type(self):
        cases = [
            {
                "type": "event_callback", "team_id": "T999999", "event_id": "Ev1",
                "event_time": NOW,
                "event": {"type": "message", "channel": "C123ABC456", "ts": "1797850000.000001"},
            },
            {
                "type": "event_callback", "team_id": "T123ABC", "event_id": "Ev2",
                "event_time": NOW,
                "event": {"type": "message", "channel": "C999999999", "ts": "1797850000.000001"},
            },
            {
                "type": "event_callback", "team_id": "T123ABC", "event_id": "Ev3",
                "event_time": NOW,
                "event": {"type": "channel_created", "channel": "C123ABC456"},
            },
        ]
        for payload in cases:
            raw, headers = signed_request(payload)
            with self.subTest(event=payload["event"]):
                with self.assertRaises(SlackEventError):
                    self.make_receiver().verify(raw, headers)

    def test_unknown_message_subtype_and_missing_event_ids_fail_closed(self):
        payload = {
            "type": "event_callback", "team_id": "T123ABC", "event_id": "EvUnknown",
            "event_time": NOW,
            "event": {
                "type": "message", "subtype": "channel_join",
                "channel": "C123ABC456", "ts": "1797850000.000001",
            },
        }
        raw, headers = signed_request(payload)
        with self.assertRaisesRegex(SlackEventError, "subtype"):
            self.make_receiver().verify(raw, headers)
        payload.pop("event_id")
        raw, headers = signed_request(payload)
        with self.assertRaisesRegex(SlackEventError, "event_id"):
            self.make_receiver().verify(raw, headers)


if __name__ == "__main__":
    unittest.main()
