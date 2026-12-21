import io
import unittest
from email.message import Message
from urllib.error import HTTPError
from unittest.mock import patch

from NOVA.knowledge_intelligence.slack_source import (
    SlackAPIError,
    UrllibSlackTransport,
)


class SlackTransportTests(unittest.TestCase):
    def response(self, body, status=200, headers=None):
        class Response(io.BytesIO):
            def __init__(self, raw):
                super().__init__(raw)
                self.status = status
                self.headers = Message()
                for key, value in (headers or {}).items():
                    self.headers[key] = value
        return Response(body)

    def test_gets_from_fixed_slack_api_host_and_keeps_token_out_of_url(self):
        seen = {}

        def fake_urlopen(request, timeout):
            seen["url"] = request.full_url
            seen["method"] = request.get_method()
            seen["headers"] = {key.lower(): value for key, value in request.header_items()}
            seen["body"] = request.data
            seen["timeout"] = timeout
            return self.response(b'{"ok":true,"messages":[]}')

        client = UrllibSlackTransport("xoxp-secret-value", timeout_seconds=7)
        with patch("NOVA.knowledge_intelligence.slack_source.urlopen", fake_urlopen):
            result = client.get("conversations.history", {"channel": "C123ABC456"})

        self.assertEqual(result.data["messages"], [])
        self.assertEqual(seen["url"], "https://slack.com/api/conversations.history?channel=C123ABC456")
        self.assertEqual(seen["method"], "GET")
        self.assertEqual(seen["headers"]["authorization"], "Bearer xoxp-secret-value")
        self.assertNotIn("xoxp-secret-value", seen["url"])
        self.assertIn("channel=C123ABC456", seen["url"])
        self.assertIsNone(seen["body"])
        self.assertEqual(seen["timeout"], 7)

    def test_api_errors_are_sanitized_and_rate_limit_header_is_preserved(self):
        def fake_urlopen(request, timeout):
            raise HTTPError(
                request.full_url, 429, "Too Many Requests",
                {"Retry-After": "60"}, io.BytesIO(b'{"token":"secret"}'),
            )

        client = UrllibSlackTransport("xoxp-secret-value")
        with patch("NOVA.knowledge_intelligence.slack_source.urlopen", fake_urlopen):
            with self.assertRaises(SlackAPIError) as caught:
                client.get("conversations.history", {"channel": "C123ABC456"})
        self.assertEqual(caught.exception.status, 429)
        self.assertEqual(caught.exception.retry_after, "60")
        self.assertNotIn("secret", str(caught.exception))
        self.assertNotIn("xoxp-secret-value", str(caught.exception))

    def test_invalid_slack_api_payload_and_oversized_response_fail_closed(self):
        client = UrllibSlackTransport("xoxp-secret-value", max_response_bytes=1024)
        with patch(
            "NOVA.knowledge_intelligence.slack_source.urlopen",
            lambda request, timeout: self.response(b'{"ok":false,"error":"invalid_auth"}'),
        ):
            with self.assertRaisesRegex(SlackAPIError, "invalid_auth"):
                client.get("conversations.history", {"channel": "C123ABC456"})

        with patch(
            "NOVA.knowledge_intelligence.slack_source.urlopen",
            lambda request, timeout: self.response(b"x" * 1025),
        ):
            with self.assertRaisesRegex(RuntimeError, "byte limit"):
                client.get("conversations.history", {"channel": "C123ABC456"})

    def test_token_type_classification_uses_prefix_without_exposing_token(self):
        self.assertEqual(UrllibSlackTransport("xoxp-user-secret").token_type, "user")
        self.assertEqual(UrllibSlackTransport("xoxb-bot-secret").token_type, "bot")
        self.assertEqual(UrllibSlackTransport("unknown-token").token_type, "unknown")

    def test_token_lookup_is_explicit_and_environment_name_is_validated(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "not set"):
                UrllibSlackTransport.from_environment("SLACK_TOKEN")
        with self.assertRaises(ValueError):
            UrllibSlackTransport.from_environment("../TOKEN")


if __name__ == "__main__":
    unittest.main()
