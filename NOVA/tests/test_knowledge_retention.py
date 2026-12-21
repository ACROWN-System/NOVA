"""Qualification tests for local retention, expiry-safe retrieval and purge tombstones."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from NOVA.knowledge_intelligence.compact import decode_compact, encode_compact
from NOVA.knowledge_intelligence.records import AccessContext, KnowledgeRecord
from NOVA.knowledge_intelligence.store import SQLiteKnowledgeStore
from NOVA.knowledge_intelligence.slack_source import SlackConversationRef, SlackPage, SlackSourceAdapter

NOW=datetime(2026,12,21,12,0,tzinfo=timezone.utc)
OWNER=AccessContext(frozenset({"owner:private"}))


def record(record_id: str, expires_at: str | None = None) -> KnowledgeRecord:
    return KnowledgeRecord(
        record_id=record_id, kind="conversation", status="observed",
        source_platform="test", source_id=record_id,
        source_uri=f"https://example.invalid/{record_id}",
        ingested_at="2026-12-20T12:00:00Z", expires_at=expires_at,
        payload={"text_excerpt":"temporary retention test project context"},
    )


class FakeSlack:
    def get(self, method, params):
        return SlackPage({"ok":True,"messages":[{
            "type":"message","ts":"1797850000.000001",
            "user":"U123ABC","text":"temporary Slack context",
        }]},{})


class KnowledgeRetentionTests(unittest.TestCase):
    def test_nkr2_roundtrip_and_nkr1_read_compatibility(self):
        expiring=record("compact-expiring","2026-12-22T12:00:00Z")
        self.assertEqual(decode_compact(encode_compact(expiring)).expires_at,expiring.expires_at)
        legacy=record("compact-legacy")
        row=json.loads(encode_compact(legacy)); row[0]="NKR1"; row.pop()
        decoded=decode_compact(json.dumps(row))
        self.assertEqual(decoded.record_id,legacy.record_id)
        self.assertIsNone(decoded.expires_at)

    def test_expired_records_are_hidden_from_all_retrieval_paths(self):
        with SQLiteKnowledgeStore() as store:
            expired=record("expired","2026-12-20T11:59:59Z")
            live=record("live")
            store.put_record(expired); store.put_record(live)
            store.add_embedding(expired.record_id,"test-model",[1.0,0.0])
            store.add_embedding(live.record_id,"test-model",[1.0,0.0])
            store.add_relation(live.record_id,"relates_to",expired.record_id,live.source_uri,live.ingested_at)
            self.assertIsNone(store.get_record(expired.record_id,OWNER))
            self.assertEqual([r.record_id for r,_ in store.search_lexical("temporary retention context",OWNER)],["live"])
            self.assertEqual([r.record_id for r,_ in store.search_vectors([1.0,0.0],"test-model",OWNER)],["live"])
            hits=store.search("temporary retention context",OWNER,relation_depth=2,limit=5)
            self.assertNotIn("expired",{hit.record.record_id for hit in hits})

    def test_repeated_ingest_can_shorten_but_never_extend_expiry(self):
        with SQLiteKnowledgeStore() as store:
            # Keep all three expiries safely in the future so this test
            # measures monotonic TTL updates, not wall-clock expiry.
            initial=record("monotonic","2099-12-22T00:00:00Z")
            later=record("monotonic","2099-12-25T00:00:00Z")
            earlier=record("monotonic","2099-12-21T13:00:00Z")
            self.assertTrue(store.put_record(initial))
            self.assertFalse(store.put_record(later))
            self.assertEqual(store.get_record("monotonic",OWNER).expires_at,initial.expires_at)
            self.assertFalse(store.put_record(earlier))
            self.assertEqual(store.get_record("monotonic",OWNER).expires_at,earlier.expires_at)

    def test_expiry_purge_removes_indexes_and_prevents_stale_replay(self):
        with SQLiteKnowledgeStore() as store:
            expired=record("purge-me","2026-12-21T11:00:00Z")
            live=record("keep-me")
            store.put_record(expired); store.put_record(live)
            store.add_embedding(expired.record_id,"test-model",[0.0,1.0])
            store.add_relation(live.record_id,"relates_to",expired.record_id,live.source_uri,live.ingested_at)
            self.assertEqual(store.count_expired(now=NOW),1)
            self.assertEqual(store.purge_expired(now=NOW,limit=1),1)
            self.assertIsNone(store.get_record("purge-me",OWNER))
            self.assertFalse(store.put_record(expired))
            self.assertEqual(store._db.execute("SELECT COUNT(*) FROM embeddings WHERE record_id='purge-me'").fetchone()[0],0)
            self.assertEqual(store._db.execute("SELECT COUNT(*) FROM relations WHERE source_id='purge-me' OR target_id='purge-me'").fetchone()[0],0)
            self.assertEqual(store._db.execute("SELECT COUNT(*) FROM record_retention_tombstones WHERE record_id='purge-me'").fetchone()[0],1)

    def test_slack_retention_is_optional_and_bound_to_checkpoint(self):
        base=SlackSourceAdapter(
            [SlackConversationRef("C123ABC456","public_channel")],
            oldest="2026-12-20T00:00:00Z",transport=FakeSlack(),
            granted_provider_scopes=("channels:history",),now_factory=lambda:NOW,
            minimum_request_interval_seconds=0,verified_tier3=True,
        )
        temporary=SlackSourceAdapter(
            [SlackConversationRef("C123ABC456","public_channel")],
            oldest="2026-12-20T00:00:00Z",transport=FakeSlack(),
            granted_provider_scopes=("channels:history",),now_factory=lambda:NOW,
            minimum_request_interval_seconds=0,verified_tier3=True,retention_seconds=86400,
        )
        self.assertNotEqual(base._resource_fingerprint,temporary._resource_fingerprint)
        no_ttl=next(base.iter_records())
        ttl_adapter=SlackSourceAdapter(
            [SlackConversationRef("C123ABC456","public_channel")],
            oldest="2026-12-20T00:00:00Z",transport=FakeSlack(),
            granted_provider_scopes=("channels:history",),now_factory=lambda:NOW,
            minimum_request_interval_seconds=0,verified_tier3=True,retention_seconds=86400,
        )
        with_ttl=next(ttl_adapter.iter_records())
        self.assertIsNone(no_ttl.expires_at)
        self.assertEqual(with_ttl.expires_at,"2026-12-22T12:00:00+00:00")

    def test_legacy_database_backfills_expiry_index(self):
        expiring=record("legacy-db","2026-12-21T11:00:00Z")
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"legacy.sqlite3"
            import sqlite3
            connection=sqlite3.connect(path)
            connection.execute("CREATE TABLE records (record_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, data_json TEXT NOT NULL, index_text TEXT NOT NULL)")
            connection.execute("INSERT INTO records VALUES (?, ?, ?, ?)",(expiring.record_id,expiring.fingerprint,json.dumps(expiring.to_dict()),expiring.index_text))
            connection.commit(); connection.close()
            with SQLiteKnowledgeStore(str(path)) as store:
                self.assertEqual(store.count_expired(now=NOW),1)
                self.assertIsNone(store.get_record("legacy-db",OWNER))


if __name__=="__main__":
    unittest.main()
