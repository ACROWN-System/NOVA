"""Actual Windows DPAPI interoperability test (runs only on Windows Actions)."""
import os
import tempfile
import unittest
from pathlib import Path

from NOVA.knowledge_intelligence.local_store import DPAPIEncryptedKnowledgeStore
from NOVA.knowledge_intelligence.records import AccessContext, KnowledgeRecord


@unittest.skipUnless(os.name == "nt", "Windows DPAPI is available only on Windows.")
class WindowsDPAPIIntegrationTests(unittest.TestCase):
    def test_real_dpapi_encrypts_and_reopens_local_database(self):
        marker = "NOVA-WINDOWS-DPAPI-SENSITIVE-MARKER-9f85e31d"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "knowledge.dpapi"
            record = KnowledgeRecord(
                record_id="dpapi-integration-record",
                kind="conversation",
                status="observed",
                source_platform="windows-test",
                source_id="local-dpapi-record",
                source_uri="https://example.invalid/dpapi-test",
                ingested_at="2026-12-21T12:00:00Z",
                payload={"text_excerpt": marker},
            )
            with DPAPIEncryptedKnowledgeStore(path) as store:
                self.assertEqual(store.encryption_mode, "windows_dpapi_user")
                self.assertTrue(store.put_record(record))

            encrypted = path.read_bytes()
            self.assertTrue(encrypted.startswith(b"NOVA-DPAPI-STORE-1\n"))
            self.assertNotIn(marker.encode("utf-8"), encrypted)

            with DPAPIEncryptedKnowledgeStore(path) as reopened:
                found = reopened.get_record(
                    "dpapi-integration-record",
                    AccessContext(frozenset({"owner:private"})),
                )
                self.assertIsNotNone(found)
                self.assertEqual(found.payload["text_excerpt"], marker)


if __name__ == "__main__":
    unittest.main()
