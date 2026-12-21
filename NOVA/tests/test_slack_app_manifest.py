import unittest
from pathlib import Path


class SlackAppManifestTests(unittest.TestCase):
    def test_manifest_requests_only_required_user_read_scopes(self):
        manifest = (
            Path(__file__).resolve().parents[1]
            / "knowledge_intelligence"
            / "slack-app-manifest.yaml"
        ).read_text(encoding="utf-8")
        self.assertIn("name: NOVA Local Knowledge", manifest)
        self.assertIn("    user:", manifest)
        for scope in ("im:read", "mpim:read", "im:history", "mpim:history"):
            with self.subTest(scope=scope):
                self.assertIn(f"      - {scope}", manifest)
        self.assertNotIn("    bot:", manifest)
        self.assertNotIn("chat:write", manifest)
        self.assertNotIn("admin", manifest)
        self.assertNotIn("event_subscriptions", manifest)
        self.assertNotIn("request_url", manifest)


if __name__ == "__main__":
    unittest.main()
