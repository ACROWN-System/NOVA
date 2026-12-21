import tempfile
import unittest
from pathlib import Path

from NOVA.knowledge_intelligence.local_store import (
    DPAPIEncryptedKnowledgeStore,
    open_local_knowledge_store,
)
from NOVA.knowledge_intelligence.records import AccessContext, KnowledgeRecord
from NOVA.knowledge_intelligence.store import SQLiteKnowledgeStore


class FakeProtector:
    def protect(self, data: bytes) -> bytes:
        return b"test-protected:" + data[::-1]

    def unprotect(self, data: bytes) -> bytes:
        prefix = b"test-protected:"
        if not data.startswith(prefix):
            raise ValueError("invalid test envelope")
        return data[len(prefix):][::-1]


def sample_record() -> KnowledgeRecord:
    return KnowledgeRecord(
        record_id="private-dm-marker",
        kind="conversation",
        status="observed",
        source_platform="slack",
        source_id="message:D123ABC456:1797850000.000001",
        source_uri="https://app.slack.com/archives/D123ABC456/p1797850000000001",
        ingested_at="2026-12-21T10:00:00Z",
        payload={"text_excerpt":"plain-text-secret-marker-do-not-write-to-disk"},
    )


class LocalStoreProtectionTests(unittest.TestCase):
    def test_encrypted_store_roundtrips_without_plaintext_on_disk(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "knowledge.dpapi"
            with DPAPIEncryptedKnowledgeStore(path, protector=FakeProtector()) as store:
                store.put_record(sample_record())
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"NOVA-DPAPI-STORE-1\n"))
            self.assertNotIn(b"plain-text-secret-marker-do-not-write-to-disk", raw)
            with DPAPIEncryptedKnowledgeStore(path, protector=FakeProtector()) as reopened:
                record = reopened.get_record(
                    "private-dm-marker", AccessContext(frozenset({"owner:private"}))
                )
                self.assertIsNotNone(record)
                self.assertEqual(record.payload["text_excerpt"],
                                 "plain-text-secret-marker-do-not-write-to-disk")

    def test_refuses_plaintext_sqlite_file_in_encrypted_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite3"
            with SQLiteKnowledgeStore(str(path)) as store:
                store.put_record(sample_record())
            with self.assertRaisesRegex(RuntimeError, "plaintext or unknown"):
                DPAPIEncryptedKnowledgeStore(path, protector=FakeProtector())

    def test_encrypted_store_refuses_corrupt_or_wrong_protector_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "knowledge.dpapi"
            path.write_bytes(b"NOVA-DPAPI-STORE-1\ncorrupt")
            with self.assertRaisesRegex(ValueError, "invalid test envelope"):
                DPAPIEncryptedKnowledgeStore(path, protector=FakeProtector())

    def test_factory_allows_explicit_protection_with_an_injectable_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "knowledge.dpapi"
            store = open_local_knowledge_store(path, encrypted=True, protector=FakeProtector())
            self.assertIsInstance(store, DPAPIEncryptedKnowledgeStore)
            store.close()
            self.assertTrue(path.exists())

    def test_plaintext_mode_remains_explicitly_available_for_ephemeral_and_nonwindows_tests(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "knowledge.sqlite3"
            store = open_local_knowledge_store(path, encrypted=False)
            self.assertIsInstance(store, SQLiteKnowledgeStore)
            self.assertEqual(store.encryption_mode, "plaintext")
            store.close()


if __name__ == "__main__":
    unittest.main()
