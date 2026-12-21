import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from NOVA.knowledge_intelligence import (
    AccessContext,
    KnowledgeRecord,
    RecordConflictError,
    SQLiteKnowledgeStore,
    decode_compact,
    encode_compact,
    ingest_from_adapter,
    ingest_records,
)


NOW = "2026-12-21T10:00:00+05:30"


def make_record(
    record_id,
    *,
    project="project-b",
    domain="distributed-systems",
    scopes=("owner:private",),
    payload=None,
):
    return KnowledgeRecord(
        record_id=record_id,
        kind="discovery",
        status="hypothesis",
        source_platform="github",
        source_id=f"issue-{record_id}",
        source_uri=f"https://github.example/issues/{record_id}",
        ingested_at=NOW,
        observed_at=NOW,
        payload=payload or {"mechanism": "idempotent retry", "observation": "deduplicate repeated work"},
        domains=(domain,),
        projects=(project,),
        concepts=("idempotency", "reliability"),
        required_scopes=scopes,
        evidence_refs=(f"https://github.example/evidence/{record_id}",),
    )


class KnowledgeIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteKnowledgeStore()
        self.owner = AccessContext(frozenset({"owner:private"}))
        self.no_access = AccessContext()

    def tearDown(self):
        self.store.close()

    def test_compact_round_trip_preserves_provenance_permissions_and_payload(self):
        record = make_record("k-001", scopes=("owner:private", "project:alpha"))
        decoded = decode_compact(encode_compact(record))
        self.assertEqual(decoded.to_dict(), record.to_dict())
        self.assertEqual(decoded.fingerprint, record.fingerprint)

    def test_compact_decoder_rejects_unknown_version_and_malformed_shape(self):
        for value in ('["NKR2"]', '["NKR1",1]'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                decode_compact(value)

    def test_private_is_default_and_requires_explicit_scope(self):
        record = make_record("private-default")
        self.store.put_record(record)
        self.assertIsNone(self.store.get_record(record.record_id, self.no_access))
        self.assertIsNotNone(self.store.get_record(record.record_id, self.owner))

    def test_record_id_is_immutable_but_identical_retries_are_idempotent(self):
        record = make_record("immutable")
        self.assertTrue(self.store.put_record(record))
        self.assertFalse(self.store.put_record(record))
        changed = make_record("immutable", payload={"mechanism": "different"})
        with self.assertRaises(RecordConflictError):
            self.store.put_record(changed)

    def test_global_search_finds_cross_project_and_cross_domain_without_filter(self):
        record = make_record("project-y", project="project-y", domain="bioinformatics", payload={"mechanism": "idempotent retry reduces duplicate operations"})
        self.store.put_record(record)
        hits = self.store.search("idempotent retry duplicate operations", self.owner)
        self.assertTrue(hits)
        self.assertEqual(hits[0].record.record_id, "project-y")

    def test_latest_source_lookup_chooses_newest_accessible_revision(self):
        first = make_record("source-old")
        second_data = make_record("source-new").to_dict()
        second_data["source_id"] = first.source_id
        second_data["observed_at"] = "2026-12-22T10:00:00+05:30"
        second = KnowledgeRecord.from_dict(second_data)
        self.store.put_record(first)
        self.store.put_record(second)

        latest = self.store.find_latest_source_record("github", first.source_id, self.owner)
        self.assertIsNotNone(latest)
        self.assertEqual(latest.record_id, "source-new")

    def test_latest_source_lookup_respects_access_scopes(self):
        record = make_record("source-private", scopes=("owner:private", "repo:private"))
        self.store.put_record(record)
        self.assertIsNone(self.store.find_latest_source_record("github", record.source_id, self.owner))
        access = AccessContext(frozenset({"owner:private", "repo:private"}))
        self.assertEqual(
            self.store.find_latest_source_record("github", record.source_id, access).record_id,
            record.record_id,
        )

    def test_explicit_project_filter_is_respected_when_requested(self):
        self.store.put_record(make_record("b", project="project-b"))
        self.store.put_record(make_record("y", project="project-y"))
        hits = self.store.search("idempotent retry reliability", self.owner, projects=("project-b",))
        self.assertEqual({hit.record.record_id for hit in hits}, {"b"})

    def test_semantic_vector_retrieval_can_find_different_wording(self):
        a = make_record("semantic-a", payload={"mechanism": "retry deduplication"})
        b = make_record("semantic-b", payload={"mechanism": "unrelated topic"})
        self.store.put_record(a)
        self.store.put_record(b)
        self.store.add_embedding(a.record_id, "test-embed-v1", (1.0, 0.0, 0.0))
        self.store.add_embedding(b.record_id, "test-embed-v1", (0.0, 1.0, 0.0))
        hits = self.store.search(
            "not present lexically", self.owner,
            query_vector=(0.99, 0.01, 0.0), model_id="test-embed-v1",
        )
        self.assertEqual(hits[0].record.record_id, "semantic-a")
        self.assertIn("semantic", hits[0].methods)

    def test_hybrid_retrieval_combines_lexical_and_semantic_methods(self):
        record = make_record("hybrid", payload={"mechanism": "idempotent retry"})
        self.store.put_record(record)
        self.store.add_embedding(record.record_id, "test-embed-v1", (1.0, 0.0))
        hits = self.store.search("idempotent retry", self.owner, query_vector=(1.0, 0.0), model_id="test-embed-v1")
        self.assertEqual(hits[0].methods, ("lexical", "semantic"))

    def test_graph_expansion_surfaces_related_record_from_unrelated_domain(self):
        source = make_record("source", project="project-b", domain="wallet-security", payload={"mechanism": "session revocation"})
        target = make_record("target", project="project-y", domain="distributed-systems", payload={"mechanism": "revocation propagation"})
        self.store.put_record(source)
        self.store.put_record(target)
        self.store.add_relation(source.record_id, "shares_mechanism_with", target.record_id, "https://github.example/relation/1", NOW)
        hits = self.store.search("session", self.owner, relation_depth=1, limit=5)
        self.assertEqual([hit.record.record_id for hit in hits], ["source", "target"])
        self.assertEqual(hits[1].methods, ("graph_expansion",))
        self.assertEqual(hits[1].related_from, "source")

    def test_graph_expansion_does_not_disclose_restricted_target(self):
        source = make_record("source", payload={"mechanism": "session revocation"})
        target = make_record("restricted", scopes=("owner:private", "source:confidential"))
        self.store.put_record(source)
        self.store.put_record(target)
        self.store.add_relation(source.record_id, "shares_mechanism_with", target.record_id, "https://github.example/relation/2", NOW)
        hits = self.store.search("session", self.owner, relation_depth=1, limit=5)
        self.assertEqual([hit.record.record_id for hit in hits], ["source"])

    def test_relation_requires_known_endpoints_and_allowed_predicate(self):
        with self.assertRaises(ValueError):
            self.store.add_relation("missing", "supports", "also-missing", "source", NOW)
        self.store.put_record(make_record("one"))
        self.store.put_record(make_record("two"))
        with self.assertRaises(ValueError):
            self.store.add_relation("one", "guesses", "two", "source", NOW)

    def test_invalid_embedding_values_and_dimension_mismatch_fail_closed(self):
        record = make_record("vector")
        self.store.put_record(record)
        for vector in ((0.0, 0.0), (1.0, float("nan")), (True, 0.1)):
            with self.subTest(vector=vector), self.assertRaises(ValueError):
                self.store.add_embedding(record.record_id, "test-embed-v1", vector)
        self.store.add_embedding(record.record_id, "test-embed-v1", (1.0, 0.0))
        with self.assertRaises(ValueError):
            self.store.search_vectors((1.0, 0.0, 0.0), "test-embed-v1", self.owner)

    def test_fts_query_operators_are_treated_as_text_not_executable_syntax(self):
        self.store.put_record(make_record("safe-query", payload={"concept": "wallet OR token"}))
        hits = self.store.search_lexical('wallet OR "token"', self.owner)
        self.assertTrue(hits)

    def test_untrusted_record_cannot_be_read_without_all_required_scopes(self):
        record = make_record("multi-scope", scopes=("owner:private", "project:alpha"))
        self.store.put_record(record)
        self.assertIsNone(self.store.get_record(record.record_id, self.owner))
        full = AccessContext(frozenset({"owner:private", "project:alpha"}))
        self.assertIsNotNone(self.store.get_record(record.record_id, full))

    def test_global_search_uses_any_relevant_terms_not_only_exact_all_term_match(self):
        record = make_record("partial-match", payload={"mechanism": "wallet session revocation propagation"})
        self.store.put_record(record)
        hits = self.store.search_lexical("wallet session cryptography unrelated", self.owner)
        self.assertTrue(hits)
        self.assertEqual(hits[0][0].record_id, "partial-match")

    def test_shared_mechanism_relation_is_discoverable_from_either_end(self):
        source = make_record("mechanism-source", project="project-y", domain="distributed-systems", payload={"mechanism": "lease fencing"})
        target = make_record("mechanism-target", project="project-b", domain="wallet-security", payload={"mechanism": "session generation counter"})
        self.store.put_record(source)
        self.store.put_record(target)
        self.store.add_relation(source.record_id, "shares_mechanism_with", target.record_id, "https://github.example/relation/symmetric", NOW)
        hits = self.store.search("lease fencing", self.owner, relation_depth=1, limit=5)
        self.assertEqual([hit.record.record_id for hit in hits], ["mechanism-source", "mechanism-target"])

    def test_source_revision_lookup_uses_indexed_metadata(self):
        old = KnowledgeRecord.from_dict({
            **make_record("source-old").to_dict(),
            "source_id": "issue:77",
            "source_revision": "rev-old",
            "observed_at": "2026-12-21T10:00:00+05:30",
        })
        new = KnowledgeRecord.from_dict({
            **make_record("source-new").to_dict(),
            "source_id": "issue:77",
            "source_revision": "rev-new",
            "observed_at": "2026-12-21T05:00:00Z",
        })
        self.store.put_record(old)
        self.store.put_record(new)

        latest = self.store.find_latest_source_record(
            "github", "issue:77", self.owner
        )
        self.assertEqual(latest.record_id, "source-new")

        plan = self.store._db.execute(
            "EXPLAIN QUERY PLAN SELECT record_id FROM record_source_index "
            "WHERE source_platform = ? AND source_id = ? "
            "ORDER BY sort_at DESC, source_revision DESC, record_id DESC",
            ("github", "issue:77"),
        ).fetchall()
        self.assertTrue(any("record_source_lookup_idx" in row[3] for row in plan))

    def test_existing_sqlite_store_is_backfilled_with_source_metadata_index(self):
        record = make_record("legacy-source-record")
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "legacy.sqlite3"
            connection = sqlite3.connect(database)
            connection.execute(
                "CREATE TABLE records (record_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, "
                "data_json TEXT NOT NULL, index_text TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO records(record_id, fingerprint, data_json, index_text) VALUES (?, ?, ?, ?)",
                (
                    record.record_id,
                    record.fingerprint,
                    json.dumps(record.to_dict(), sort_keys=True, separators=(",", ":")),
                    record.index_text,
                ),
            )
            connection.commit()
            connection.close()

            with SQLiteKnowledgeStore(str(database)) as migrated:
                found = migrated.find_latest_source_record(
                    record.source_platform, record.source_id, self.owner
                )
                self.assertIsNotNone(found)
                self.assertEqual(found.record_id, record.record_id)

    def test_relationship_metadata_is_validated_and_timestamp_normalized(self):
        source = make_record("relation-validation-source")
        target = make_record("relation-validation-target")
        self.store.put_record(source)
        self.store.put_record(target)

        self.assertTrue(
            self.store.add_relation(
                source.record_id,
                "supports",
                target.record_id,
                " https://github.example/evidence/relation ",
                "2026-12-21T04:30:00Z",
            )
        )
        row = self.store._db.execute(
            "SELECT source_uri, created_at FROM relations WHERE source_id = ?",
            (source.record_id,),
        ).fetchone()
        self.assertEqual(row["source_uri"], "https://github.example/evidence/relation")
        self.assertEqual(row["created_at"], "2026-12-21T04:30:00+00:00")

        with self.assertRaisesRegex(ValueError, "different records"):
            self.store.add_relation(source.record_id, "supports", source.record_id, "https://example.invalid", NOW)
        with self.assertRaisesRegex(ValueError, "ISO-8601"):
            self.store.add_relation(source.record_id, "supports", target.record_id, "https://example.invalid", "not-a-date")
        with self.assertRaisesRegex(ValueError, "timezone"):
            self.store.add_relation(source.record_id, "supports", target.record_id, "https://example.invalid", "2026-12-21T04:30:00")
        with self.assertRaisesRegex(ValueError, "4096-byte"):
            self.store.add_relation(source.record_id, "supports", target.record_id, "https://example.invalid/" + ("x" * 4100), NOW)

    def test_directional_transfer_relation_is_not_traversed_backwards(self):
        source = make_record("transfer-source", project="project-y", payload={"mechanism": "unique-source-method-omega"})
        target = make_record("transfer-target", project="project-b", payload={"mechanism": "unique-target-method-sigma"})
        self.store.put_record(source)
        self.store.put_record(target)
        self.store.add_relation(source.record_id, "potentially_transfers_to", target.record_id, "https://github.example/relation/directional", NOW)
        hits = self.store.search("sigma", self.owner, relation_depth=1, limit=5)
        self.assertEqual([hit.record.record_id for hit in hits], ["transfer-target"])

    def test_ingestion_is_idempotent_and_source_neutral(self):
        records = [make_record("ingest-a"), make_record("ingest-b", project="project-y")]
        first = ingest_records(records, self.store)
        second = ingest_records(records, self.store)
        self.assertEqual((first.inserted, first.unchanged), (2, 0))
        self.assertEqual((second.inserted, second.unchanged), (0, 2))

    def test_adapter_ingestion_uses_declared_platform_and_checkpoint(self):
        class FakeAdapter:
            source_platform = "github"

            def iter_records(self, checkpoint=None):
                self.asserted_checkpoint = checkpoint
                return [make_record("adapter-a")]

        adapter = FakeAdapter()
        result = ingest_from_adapter(adapter, self.store, checkpoint="cursor-1")
        self.assertEqual(adapter.asserted_checkpoint, "cursor-1")
        self.assertEqual((result.inserted, result.unchanged), (1, 0))

    def test_adapter_must_declare_source_platform(self):
        class InvalidAdapter:
            def iter_records(self, checkpoint=None):
                return []

        with self.assertRaises(ValueError):
            ingest_from_adapter(InvalidAdapter(), self.store)

    def test_graph_discovery_reserves_results_when_direct_matches_are_abundant(self):
        source = make_record("a-source", payload={"mechanism": "crossdomainmarker"})
        target = make_record("z-related", project="project-y", domain="different-domain", payload={"mechanism": "distinctive external mechanism"})
        self.store.put_record(source)
        self.store.put_record(target)
        for index in range(4):
            self.store.put_record(make_record(f"direct-{index}", payload={"mechanism": "crossdomainmarker"}))
        self.store.add_relation(source.record_id, "shares_mechanism_with", target.record_id, "https://github.example/relation/reserved-slot", NOW)
        hits = self.store.search("crossdomainmarker", self.owner, limit=3, relation_slots=1)
        self.assertIn("z-related", [hit.record.record_id for hit in hits])
        related = next(hit for hit in hits if hit.record.record_id == "z-related")
        self.assertEqual(related.methods, ("graph_expansion",))

    def test_adapter_rejects_records_claiming_a_different_source_platform(self):
        class MismatchedAdapter:
            source_platform = "slack"

            def iter_records(self, checkpoint=None):
                return [make_record("mismatch")]

        with self.assertRaisesRegex(ValueError, "does not match"):
            ingest_from_adapter(MismatchedAdapter(), self.store)


    def test_identical_source_revision_is_idempotent_across_ingestion_times(self):
        first = make_record("same-source-revision")
        later_time = (datetime.fromisoformat(NOW) + timedelta(minutes=10)).isoformat()
        second_data = first.to_dict()
        second_data["ingested_at"] = later_time
        second = KnowledgeRecord.from_dict(second_data)

        self.assertNotEqual(first.ingested_at, second.ingested_at)
        self.assertEqual(first.fingerprint, second.fingerprint)
        self.assertTrue(self.store.put_record(first))
        self.assertFalse(self.store.put_record(second))

    def test_record_metadata_is_trimmed_and_timestamps_are_canonical(self):
        data = make_record("metadata-normalization").to_dict()
        data["record_id"] = "  normalized-record  "
        data["source_platform"] = "  github  "
        data["source_revision"] = "  revision-1  "
        data["actor_ref"] = "  actor-1  "
        data["ingested_at"] = "2026-12-21T04:30:00Z"
        data["observed_at"] = "2026-12-21T04:30:00+00:00"

        record = KnowledgeRecord.from_dict(data)

        self.assertEqual(record.record_id, "normalized-record")
        self.assertEqual(record.source_platform, "github")
        self.assertEqual(record.source_revision, "revision-1")
        self.assertEqual(record.actor_ref, "actor-1")
        self.assertEqual(record.ingested_at, "2026-12-21T04:30:00+00:00")
        self.assertEqual(record.observed_at, "2026-12-21T04:30:00+00:00")

        offset_data = make_record("utc-offset-normalization").to_dict()
        offset_data["observed_at"] = "2026-12-21T10:00:00+05:30"
        offset_record = KnowledgeRecord.from_dict(offset_data)
        self.assertEqual(offset_record.observed_at, "2026-12-21T04:30:00+00:00")

    def test_record_metadata_and_reference_collections_have_size_limits(self):
        base = make_record("metadata-boundaries")
        cases = []

        data = base.to_dict()
        data["record_id"] = "r" * 513
        cases.append(data)

        data = base.to_dict()
        data["source_uri"] = "https://example.invalid/" + ("x" * 4100)
        cases.append(data)

        data = base.to_dict()
        data["source_revision"] = "v" * 1025
        cases.append(data)

        data = base.to_dict()
        data["domains"] = [f"domain-{index}" for index in range(65)]
        cases.append(data)

        data = base.to_dict()
        data["evidence_refs"] = [f"evidence:{index}" for index in range(129)]
        cases.append(data)

        data = base.to_dict()
        data["evidence_refs"] = ["evidence:" + ("x" * 4100)]
        cases.append(data)

        for candidate in cases:
            with self.subTest(field=next(
                (key for key in ("record_id", "source_uri", "source_revision", "domains", "evidence_refs")
                 if candidate.get(key) != base.to_dict().get(key)),
                "unknown",
            )):
                with self.assertRaises(ValueError):
                    KnowledgeRecord.from_dict(candidate)

    def test_record_payload_is_deeply_immutable(self):
        source_payload = {
            "mechanism": "stable",
            "nested": {"items": ["one", "two"]},
        }
        record = make_record("deep-immutable", payload=source_payload)
        source_payload["nested"]["items"].append("changed-after-construction")

        self.assertEqual(record.payload["nested"]["items"], ("one", "two"))
        with self.assertRaises(TypeError):
            record.payload["nested"]["new"] = "mutated"
        with self.assertRaises(AttributeError):
            record.payload["nested"]["items"].append("mutated")

        exported = record.to_dict()
        exported["payload"]["nested"]["items"].append("export-copy-only")
        self.assertEqual(record.payload["nested"]["items"], ("one", "two"))
        round_trip = decode_compact(encode_compact(record))
        self.assertEqual(round_trip.fingerprint, record.fingerprint)

    def test_record_fingerprint_changes_when_source_revision_or_payload_changes(self):
        original = make_record("revision-sensitive")
        changed_payload = make_record(
            "revision-sensitive",
            payload={"mechanism": "new source observation"},
        )
        changed_revision_data = original.to_dict()
        changed_revision_data["source_revision"] = "updated-source-revision"
        changed_revision = KnowledgeRecord.from_dict(changed_revision_data)

        self.assertNotEqual(original.fingerprint, changed_payload.fingerprint)
        self.assertNotEqual(original.fingerprint, changed_revision.fingerprint)



    def test_event_tombstone_purges_all_revisions_and_prevents_resurrection(self):
        first_data = make_record("slack-rev-one").to_dict()
        first_data.update({
            "source_platform": "slack",
            "source_id": "message:C123ABC456:1797850000.000001",
            "source_uri": "https://app.slack.com/archives/C123ABC456/p1797850000000001",
            "payload": {"text_excerpt": "unique sensitive slack payload", "marker": "needle-slack-tombstone"},
        })
        second_data = dict(first_data)
        second_data["record_id"] = "slack-rev-two"
        second_data["source_revision"] = "edited-revision"
        second_data["payload"] = {"text_excerpt": "edited sensitive slack payload", "marker": "needle-slack-tombstone"}
        first = KnowledgeRecord.from_dict(first_data)
        second = KnowledgeRecord.from_dict(second_data)
        self.store.put_record(first)
        self.store.put_record(second)
        self.store.add_relation(
            second.record_id, "supersedes", first.record_id,
            second.source_uri, NOW,
        )
        self.store.add_embedding(first.record_id, "test", (1.0, 0.0))
        self.store.add_embedding(second.record_id, "test", (0.0, 1.0))

        removed = self.store.tombstone_source(
            "slack",
            first.source_id,
            "EvDeleteUnique001",
            "2026-12-21T11:00:00Z",
            first.source_uri,
            received_at="2026-12-21T11:00:01Z",
        )
        self.assertEqual(removed, 2)
        self.assertTrue(self.store.has_source_tombstone("slack", first.source_id))
        self.assertTrue(self.store.has_source_event("slack", "EvDeleteUnique001"))
        self.assertIsNone(self.store.get_record(first.record_id, self.owner))
        self.assertIsNone(self.store.get_record(second.record_id, self.owner))
        self.assertFalse(self.store.search_lexical("needle-slack-tombstone", self.owner))
        self.assertEqual(
            self.store._db.execute("SELECT COUNT(*) FROM relations").fetchone()[0], 0
        )
        self.assertEqual(
            self.store._db.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0], 0
        )
        stale = KnowledgeRecord.from_dict({
            **first.to_dict(),
            "record_id": "slack-stale-history-copy",
            "source_revision": "stale-history",
        })
        self.assertFalse(self.store.put_record(stale))
        self.assertIsNone(
            self.store.tombstone_source(
                "slack", first.source_id, "EvDeleteUnique001",
                "2026-12-21T11:00:00Z", first.source_uri,
                received_at="2026-12-21T11:05:00Z",
            )
        )

    def test_event_receipts_are_idempotent_and_survive_store_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "events.sqlite3"
            store = SQLiteKnowledgeStore(str(database))
            self.assertTrue(
                store.record_source_event(
                    "slack", "EvPersistent001", "message",
                    "2026-12-21T10:00:00Z", "2026-12-21T10:00:01Z",
                )
            )
            self.assertFalse(
                store.record_source_event(
                    "slack", "EvPersistent001", "message",
                    "2026-12-21T10:00:00Z", "2026-12-21T10:00:02Z",
                )
            )
            store.close()
            with SQLiteKnowledgeStore(str(database)) as reopened:
                self.assertTrue(reopened.has_source_event("slack", "EvPersistent001"))


    def test_source_tombstone_persists_across_store_reopen(self):
        record = make_record("persistent-slack-message")
        data = record.to_dict()
        data["source_platform"] = "slack"
        data["source_id"] = "message:C123ABC456:1797850000.000001"
        data["source_uri"] = "https://app.slack.com/archives/C123ABC456/p1797850000000001"
        data["payload"] = {"text_excerpt": "never resurrect deleted context"}
        record = KnowledgeRecord.from_dict(data)
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "tombstone.sqlite3"
            store = SQLiteKnowledgeStore(str(database))
            store.put_record(record)
            removed = store.tombstone_source(
                "slack", record.source_id, "EvPersistentDelete001",
                "2026-12-21T11:00:00Z", record.source_uri,
                received_at="2026-12-21T11:00:01Z",
            )
            self.assertEqual(removed, 1)
            store.close()

            with SQLiteKnowledgeStore(str(database)) as reopened:
                self.assertTrue(reopened.has_source_tombstone("slack", record.source_id))
                stale = KnowledgeRecord.from_dict({
                    **record.to_dict(),
                    "record_id": "persistent-slack-message-stale",
                })
                self.assertFalse(reopened.put_record(stale))
                self.assertFalse(reopened.search_lexical("resurrect deleted context", self.owner))


if __name__ == "__main__":
    unittest.main()
