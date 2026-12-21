# NOVA Knowledge Intelligence Core

This package is the source-independent implementation of the Global Knowledge Intelligence Architecture in the parent NOVA directory.

## Components

- records.py — compact, provenance-bearing KnowledgeRecord and scope-based AccessContext.
- compact.py — versioned NKR1 compact JSON envelope.
- store.py — SQLite records, relations, optional FTS5, stored vectors, hybrid retrieval, and bounded graph expansion.
- ingest.py — source-neutral adapter contract and idempotent ingestion with checkpoint reporting.
- github_source.py — read-only, incremental GitHub adapter for issues/PR summaries, issue comments, and inline PR review comments.
- providers.py — model-neutral interface for future embedding providers; it makes no network calls.

## Read-only GitHub ingestion

The connector is deliberately opt-in. It does not run automatically and never writes to GitHub.

    from NOVA.knowledge_intelligence import (
        AccessContext,
        GitHubSourceAdapter,
        SQLiteKnowledgeStore,
        UrllibGitHubTransport,
        ingest_from_adapter,
    )

    # For a public repository, an unauthenticated GET is supported.
    # For a private repository, set GITHUB_TOKEN or GH_TOKEN in the
    # process environment and call from_environment() explicitly.
    transport = UrllibGitHubTransport.from_environment()
    adapter = GitHubSourceAdapter(
        "ACROWN-System/NOVA",
        transport=transport,
        # Default: owner-private. This is intentionally not public access.
        required_scopes=("owner:private",),
    )

    with SQLiteKnowledgeStore("nova-knowledge.sqlite3") as store:
        access = AccessContext(frozenset({"owner:private"}))
        result = ingest_from_adapter(adapter, store, checkpoint=None)

        # Persist this checkpoint only when the scan completed.
        if result.complete_scan:
            next_checkpoint = result.checkpoint_after

A checkpoint is a JSON string with independent high-water marks for:
- repository issues (including pull-request summaries);
- issue discussion comments;
- inline pull-request review comments.

When both the source record and its comments are present in the local store, ingestion creates a provenance-bearing discussed_in relationship from each comment to its issue or pull request. Searches from the parent record can navigate to its contributions as has_contribution. Incremental comment-only batches can link to the latest already-ingested parent revision.

The adapter follows GitHub's Link pagination headers, requests pages serially, and accepts the endpoint-supported page, after/before, and since cursor forms. It validates the host, repository endpoint shape, sequential page advancement or cursor advancement, and unchanged non-cursor filters. GitHub sometimes returns a numeric repository URL in Link headers; the adapter rebuilds that request against the configured owner/repository path instead of trusting the returned path. It applies a five-minute overlap to reduce timestamp-boundary misses and stops rather than retrying automatically on rate-limit or permission errors. The default page cap is 20 pages per stream. If any stream is truncated by that cap, complete_scan is false and the caller must not advance its saved checkpoint. The connector does not install webhooks or schedule polling.

A private-repository fine-grained token should be read-only and limited to the repository. GitHub documents Issues: read for issue listing, and Issues: read or Pull requests: read for issue comments; inline review comments require Pull requests: read. Public repositories can be read without a token. Do not place token values in source files, logs, issue text, or the database. The environment helper is opt-in; the constructor never searches the environment automatically.

The connector stores a bounded body excerpt, byte/character counts, a SHA-256 digest of the full source body, author attribution, source revision, timestamps, and a validated source URL. It does not copy an unlimited transcript into NOVA. By default, bodies up to 5,000 UTF-8 bytes are retained; larger bodies retain a 1,200-byte excerpt plus digest and source reference. The complete source remains on GitHub.

**Not included yet:** GitHub commits and changed files, review-submission decisions (approved/changes requested), release and workflow artifacts, discussions, Slack, Discord, email, or other services. The connector is a read-only source adapter, not an autonomous community participant or response/publishing tool.

## Minimal local record use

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

- No provider/API call or embedding generation occurs in the core, except when a caller explicitly invokes the GitHub read-only adapter.
- add_embedding() accepts vectors supplied by an independently authorized provider or test fixture.
- The local vector path scans stored vectors linearly.
- Records are private by default; pass explicit scopes to access them.
- Record payloads are recursively immutable after construction; serialization returns independent ordinary JSON copies.
- Repeat ingestion of the same source revision is idempotent; the local ingestion timestamp is not part of the source-content fingerprint.
- Original sources remain authoritative; do not replace them with compact records.
- NKR1 is a compact data protocol, not a learned Neuralese language or a model hidden-state channel.

## Local command-line runner

A standard-library command is included for a deliberate local import:

    python -m NOVA.knowledge_intelligence.ingest_github --repository ACROWN-System/NOVA --database ./nova-knowledge.sqlite3 --checkpoint ./nova-github-checkpoint.json

The command:
- opens or creates a local SQLite database;
- reads only the configured repository;
- reads GITHUB_TOKEN or GH_TOKEN only through the explicit environment helper;
- uses a separately saved per-stream checkpoint;
- saves the new checkpoint atomically only after a complete scan;
- leaves the previous checkpoint unchanged when a scan is incomplete or fails;
- prints counts and scan status, never source bodies or token values.

For a public repository no token is required. For a private repository, configure a fine-grained read-only token in the process environment and remove it after use. Do not paste a token into a chat, issue, source file, shell history, or log. Keep the local SQLite file and checkpoint in a private location. The SQLite file is not encrypted by this package.

The adapter does not yet propagate source deletions or retention events into the local store. Do not use it as a durable archive for sensitive content until a deletion/retention policy is implemented and tested.

## Manual live qualification workflow

The repository also includes a manually dispatched GitHub Actions workflow, NOVA GitHub Knowledge Source Qualification. After this PR is merged, it can perform a bounded read-only qualification against a public repository (default: ACROWN-System/NOVA). It uses only the ephemeral runner filesystem, does not upload the local database or source records, and reports record/relation counts and scan completion. It is not scheduled and does not execute automatically. This separately dispatched workflow has not yet been run against a live repository.

The PR CI's branch-specific live smoke test has run successfully against the public NOVA repository. See [the recorded qualification evidence](QUALIFICATION-2026-12-21.md): 301 unit tests passed; the live two-page-per-stream check ingested 394 records and 210 relationships with zero GitHub write operations. The scan was deliberately partial (complete_scan=false), so it is not evidence of a full repository import.
