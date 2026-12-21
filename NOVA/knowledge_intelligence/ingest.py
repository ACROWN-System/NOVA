"""Source-neutral ingestion boundary for NOVA knowledge adapters.

Adapters must emit compact, provenance-bearing KnowledgeRecord objects. They
must not copy whole private transcripts into the index as a default behavior.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Protocol

from .records import KnowledgeRecord
from .store import SQLiteKnowledgeStore


class KnowledgeSourceAdapter(Protocol):
    """Minimal adapter contract for GitHub, Slack, forums and future sources."""

    source_platform: str

    def iter_records(self, checkpoint: str | None = None) -> Iterable[KnowledgeRecord]:
        """Yield normalized knowledge records from an authorized source scope."""
        ...


@dataclass(frozen=True)
class KnowledgeRelation:
    source_id: str
    predicate: str
    target_id: str
    source_uri: str
    created_at: str


@dataclass(frozen=True)
class IngestResult:
    inserted: int
    unchanged: int
    relations_inserted: int = 0
    checkpoint_after: str | None = None
    complete_scan: bool | None = None


def ingest_records(
    records: Iterable[KnowledgeRecord], store: SQLiteKnowledgeStore
) -> IngestResult:
    """Idempotently ingest normalized records without altering source evidence."""
    inserted = 0
    unchanged = 0
    for record in records:
        if not isinstance(record, KnowledgeRecord):
            raise TypeError("source adapters must yield KnowledgeRecord instances.")
        if store.put_record(record):
            inserted += 1
        else:
            unchanged += 1
    return IngestResult(inserted=inserted, unchanged=unchanged)


def ingest_from_adapter(
    adapter: KnowledgeSourceAdapter,
    store: SQLiteKnowledgeStore,
    *,
    checkpoint: str | None = None,
) -> IngestResult:
    """Ingest one explicitly supplied adapter batch; no connector is auto-run."""
    platform = getattr(adapter, "source_platform", None)
    if not isinstance(platform, str) or not platform.strip():
        raise ValueError("adapter must declare a non-empty source_platform.")
    records = adapter.iter_records(checkpoint)

    def validated_records() -> Iterable[KnowledgeRecord]:
        for record in records:
            if not isinstance(record, KnowledgeRecord):
                raise TypeError("source adapters must yield KnowledgeRecord instances.")
            if record.source_platform != platform:
                raise ValueError(
                    "record source_platform does not match the adapter declaration."
                )
            yield record

    result = ingest_records(validated_records(), store)
    relation_count = 0
    relation_iterator = getattr(adapter, "iter_relations", None)
    if callable(relation_iterator):
        for relation in relation_iterator(store):
            if not isinstance(relation, KnowledgeRelation):
                raise TypeError("adapter iter_relations() must yield KnowledgeRelation instances.")
            if store.add_relation(
                relation.source_id,
                relation.predicate,
                relation.target_id,
                relation.source_uri,
                relation.created_at,
            ):
                relation_count += 1

    complete_scan = getattr(adapter, "complete_scan", None)
    checkpoint_after = getattr(adapter, "checkpoint_after", None)
    # A checkpoint may represent either a completed high-water mark or a safe
    # continuation cursor for a page-capped scan. Adapters return None when a
    # failed/incomplete scan cannot be resumed safely.
    return IngestResult(
        inserted=result.inserted,
        unchanged=result.unchanged,
        relations_inserted=relation_count,
        checkpoint_after=checkpoint_after if isinstance(checkpoint_after, str) else None,
        complete_scan=complete_scan if isinstance(complete_scan, bool) else None,
    )
