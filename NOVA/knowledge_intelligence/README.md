# NOVA Knowledge Intelligence Core

This package is the initial source-independent implementation of the Global Knowledge Intelligence Architecture in the parent NOVA directory.

## Components

- records.py — compact, provenance-bearing KnowledgeRecord and scope-based AccessContext.
- compact.py — versioned NKR1 compact JSON envelope.
- store.py — SQLite records, relations, optional FTS5, stored vectors, hybrid retrieval, and bounded graph expansion.
- ingest.py — source-neutral adapter contract and idempotent ingestion.
- providers.py — model-neutral interface for future embedding providers; it makes no network calls.

## Minimal use

    from NOVA.knowledge_intelligence import (
        AccessContext,
        KnowledgeRecord,
        SQLiteKnowledgeStore,
        encode_compact,
        ingest_records,
    )

    record = KnowledgeRecord(
        record_id="example:discovery:001",
        kind="discovery",
        status="hypothesis",
        source_platform="github",
        source_id="issue:42",
        source_uri="https://github.com/example/project/issues/42",
        source_revision="comment:123",
        ingested_at="2026-12-21T10:00:00+05:30",
        observed_at="2026-12-21T09:45:00+05:30",
        actor_ref="participant:internal-042",
        domains=("distributed-systems",),
        projects=("project-y",),
        concepts=("idempotency", "retry-control"),
        required_scopes=("owner:private",),
        payload={"mechanism": "persisted idempotency key prevents duplicate execution"},
        evidence_refs=("https://github.com/example/project/issues/42#issuecomment-123",),
    )

    with SQLiteKnowledgeStore("nova-knowledge.sqlite3") as store:
        ingest_records([record], store)
        access = AccessContext(frozenset({"owner:private"}))
        results = store.search("prevent duplicate execution", access)
        compact = encode_compact(record)

The sample uses a local persistent database path; the library does not create a shared service, encrypt the database, or obtain platform authorization. Use SQLiteKnowledgeStore() for an in-memory store.

## Important limits

- No platform connector is automatically run.
- No provider/API call or embedding generation occurs in the core.
- add_embedding() accepts vectors supplied by an independently authorized provider or test fixture.
- The local vector path scans stored vectors linearly.
- Records are private by default; pass explicit scopes to access them.
- Original sources remain authoritative; do not replace them with compact records.
- NKR1 is a compact data protocol, not a learned Neuralese language or a model hidden-state channel.
