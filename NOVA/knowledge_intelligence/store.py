"""Dependency-free SQLite store for compact knowledge, relations and vectors."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import re
import sqlite3
import struct
from typing import Iterable, Sequence

from .records import AccessContext, KnowledgeRecord, RELATIONS

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


class RecordConflictError(ValueError):
    """An immutable record identifier was reused for different knowledge."""


@dataclass(frozen=True)
class SearchHit:
    record: KnowledgeRecord
    score: float
    methods: tuple[str, ...]
    relation_path: tuple[str, ...] = ()
    related_from: str | None = None


class SQLiteKnowledgeStore:
    """Small local baseline; replaceable by a remote store/index adapter at scale.

    No external service, API key, model call or third-party Python dependency is
    required. FTS5 and local cosine search are qualification/backstop paths, not
    a claim that a linear vector scan is appropriate for a very large corpus.
    """

    def __init__(self, database: str = ":memory:") -> None:
        self.encryption_mode = "plaintext"
        self._db = sqlite3.connect(database)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS records (
                record_id TEXT PRIMARY KEY,
                fingerprint TEXT NOT NULL,
                data_json TEXT NOT NULL,
                index_text TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS record_source_index (
                record_id TEXT PRIMARY KEY REFERENCES records(record_id) ON DELETE CASCADE,
                source_platform TEXT NOT NULL,
                source_id TEXT NOT NULL,
                sort_at TEXT NOT NULL,
                source_revision TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS record_retention_index (
                record_id TEXT PRIMARY KEY REFERENCES records(record_id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS record_retention_expiry_idx
                ON record_retention_index(expires_at);
            CREATE TABLE IF NOT EXISTS record_retention_tombstones (
                record_id TEXT PRIMARY KEY,
                purged_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS record_source_lookup_idx
                ON record_source_index(source_platform, source_id, sort_at DESC, source_revision DESC);
            CREATE TABLE IF NOT EXISTS relations (
                source_id TEXT NOT NULL REFERENCES records(record_id) ON DELETE CASCADE,
                predicate TEXT NOT NULL,
                target_id TEXT NOT NULL REFERENCES records(record_id) ON DELETE CASCADE,
                source_uri TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (source_id, predicate, target_id)
            );
            CREATE INDEX IF NOT EXISTS relations_target_idx ON relations(target_id);
            CREATE TABLE IF NOT EXISTS embeddings (
                record_id TEXT NOT NULL REFERENCES records(record_id) ON DELETE CASCADE,
                model_id TEXT NOT NULL,
                dimensions INTEGER NOT NULL,
                vector BLOB NOT NULL,
                PRIMARY KEY (record_id, model_id)
            );
            CREATE TABLE IF NOT EXISTS source_event_receipts (
                source_platform TEXT NOT NULL,
                event_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                event_at TEXT NOT NULL,
                received_at TEXT NOT NULL,
                PRIMARY KEY (source_platform, event_id)
            );
            CREATE TABLE IF NOT EXISTS source_tombstones (
                source_platform TEXT NOT NULL,
                source_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                deleted_at TEXT NOT NULL,
                source_uri TEXT NOT NULL,
                PRIMARY KEY (source_platform, source_id)
            );
            CREATE INDEX IF NOT EXISTS source_event_receipts_time_idx
                ON source_event_receipts(source_platform, received_at);
            """
        )
        self._backfill_source_index()
        self._backfill_retention_index()
        self.fts_available = True
        try:
            self._db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS records_fts "
                "USING fts5(record_id UNINDEXED, index_text, tokenize='unicode61')"
            )
        except sqlite3.OperationalError:
            self.fts_available = False

    def _backfill_source_index(self) -> None:
        """One-time metadata backfill for SQLite stores created before the index."""
        missing = self._db.execute(
            "SELECT r.record_id, r.data_json FROM records AS r "
            "LEFT JOIN record_source_index AS s ON s.record_id = r.record_id "
            "WHERE s.record_id IS NULL"
        ).fetchall()
        if not missing:
            return
        with self._db:
            for row in missing:
                record = KnowledgeRecord.from_dict(json.loads(row["data_json"]))
                self._db.execute(
                    "INSERT OR IGNORE INTO record_source_index "
                    "(record_id, source_platform, source_id, sort_at, source_revision) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        record.record_id,
                        record.source_platform,
                        record.source_id,
                        record.observed_at or record.ingested_at,
                        record.source_revision or "",
                    ),
                )

    def _backfill_retention_index(self) -> None:
        """Backfill expiry metadata for existing databases."""
        rows = self._db.execute(
            "SELECT record_id, data_json FROM records "
            "WHERE record_id NOT IN (SELECT record_id FROM record_retention_index)"
        ).fetchall()
        if not rows:
            return
        with self._db:
            for row in rows:
                value = json.loads(row["data_json"]).get("expires_at")
                if value is not None:
                    normalized = self._normalize_source_event_time(value, "expires_at")
                    self._db.execute(
                        "INSERT OR IGNORE INTO record_retention_index(record_id, expires_at) VALUES (?, ?)",
                        (row["record_id"], normalized),
                    )

    def _normalize_retention_now(self, now=None) -> str:
        if now is None:
            return datetime.now(timezone.utc).isoformat()
        if isinstance(now, datetime):
            if now.tzinfo is None or now.utcoffset() is None:
                raise ValueError("now must include a timezone offset.")
            return now.astimezone(timezone.utc).isoformat()
        if isinstance(now, str):
            return self._normalize_source_event_time(now, "now")
        raise ValueError("now must be a timezone-aware datetime or ISO-8601 string.")

    def count_expired(self, *, now=None) -> int:
        """Count expired records without deleting them."""
        cutoff = self._normalize_retention_now(now)
        row = self._db.execute(
            "SELECT COUNT(*) AS total FROM record_retention_index WHERE expires_at <= ?",
            (cutoff,),
        ).fetchone()
        return int(row["total"])

    def purge_expired(self, *, now=None, limit: int = 500) -> int:
        """Purge a bounded batch, keeping only body-free record-ID tombstones."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10000:
            raise ValueError("limit must be an integer between 1 and 10000.")
        cutoff = self._normalize_retention_now(now)
        self._db.execute("BEGIN IMMEDIATE")
        try:
            rows = self._db.execute(
                "SELECT record_id FROM record_retention_index "
                "WHERE expires_at <= ? ORDER BY expires_at, record_id LIMIT ?",
                (cutoff, limit),
            ).fetchall()
            ids = [row["record_id"] for row in rows]
            if not ids:
                self._db.commit()
                return 0
            purged_at = datetime.now(timezone.utc).isoformat()
            for record_id in ids:
                self._db.execute(
                    "INSERT OR IGNORE INTO record_retention_tombstones(record_id, purged_at) VALUES (?, ?)",
                    (record_id, purged_at),
                )
                if self.fts_available:
                    self._db.execute("DELETE FROM records_fts WHERE record_id = ?", (record_id,))
                self._db.execute("DELETE FROM records WHERE record_id = ?", (record_id,))
            self._db.commit()
            return len(ids)
        except Exception:
            self._db.rollback()
            raise

    def _is_expired(self, record_id: str, *, now=None) -> bool:
        cutoff = self._normalize_retention_now(now)
        return self._db.execute(
            "SELECT 1 FROM record_retention_index WHERE record_id = ? AND expires_at <= ?",
            (record_id, cutoff),
        ).fetchone() is not None

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> "SQLiteKnowledgeStore":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    @staticmethod
    def _normalize_source_event_time(value: str, field: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp.")
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp.") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError(f"{field} must include a timezone offset.")
        return parsed.astimezone(timezone.utc).isoformat()

    def has_source_tombstone(self, source_platform: str, source_id: str) -> bool:
        """True when authoritative source deletion must prevent history re-import."""
        if not all(isinstance(value, str) and value.strip() for value in (source_platform, source_id)):
            raise ValueError("source_platform and source_id must be non-empty strings.")
        return self._db.execute(
            "SELECT 1 FROM source_tombstones WHERE source_platform = ? AND source_id = ?",
            (source_platform.strip(), source_id.strip()),
        ).fetchone() is not None

    def has_source_event(self, source_platform: str, event_id: str) -> bool:
        if not all(isinstance(value, str) and value.strip() for value in (source_platform, event_id)):
            raise ValueError("source_platform and event_id must be non-empty strings.")
        return self._db.execute(
            "SELECT 1 FROM source_event_receipts WHERE source_platform = ? AND event_id = ?",
            (source_platform.strip(), event_id.strip()),
        ).fetchone() is not None

    def record_source_event(
        self,
        source_platform: str,
        event_id: str,
        event_type: str,
        event_at: str,
        received_at: str,
    ) -> bool:
        """Persist a source event receipt after its associated action succeeds."""
        for value, field in (
            (source_platform, "source_platform"),
            (event_id, "event_id"),
            (event_type, "event_type"),
        ):
            if not isinstance(value, str) or not value.strip() or len(value.encode("utf-8")) > 256:
                raise ValueError(f"{field} must be a non-empty bounded string.")
        normalized_event_at = self._normalize_source_event_time(event_at, "event_at")
        normalized_received_at = self._normalize_source_event_time(received_at, "received_at")
        with self._db:
            cursor = self._db.execute(
                "INSERT OR IGNORE INTO source_event_receipts "
                "(source_platform, event_id, event_type, event_at, received_at) VALUES (?, ?, ?, ?, ?)",
                (source_platform.strip(), event_id.strip(), event_type.strip(), normalized_event_at, normalized_received_at),
            )
        return cursor.rowcount > 0

    def tombstone_source(
        self,
        source_platform: str,
        source_id: str,
        event_id: str,
        deleted_at: str,
        source_uri: str,
        *,
        received_at: str,
    ) -> int | None:
        """Atomically deduplicate a deletion event, purge indexed revisions and tombstone the source.

        Returns the number of source revisions purged. A duplicate event returns
        None. The compact tombstone has no message body or author data and
        prevents later history re-ingestion of the deleted source identifier.
        """
        for value, field, limit in (
            (source_platform, "source_platform", 100),
            (source_id, "source_id", 512),
            (event_id, "event_id", 256),
            (source_uri, "source_uri", 4096),
        ):
            if not isinstance(value, str) or not value.strip() or len(value.encode("utf-8")) > limit:
                raise ValueError(f"{field} must be a non-empty string within {limit} bytes.")
            if "\n" in value or "\r" in value:
                raise ValueError(f"{field} must not contain line breaks.")
        normalized_deleted_at = self._normalize_source_event_time(deleted_at, "deleted_at")
        normalized_received_at = self._normalize_source_event_time(received_at, "received_at")
        removed_count = 0
        with self._db:
            receipt = self._db.execute(
                "INSERT OR IGNORE INTO source_event_receipts "
                "(source_platform, event_id, event_type, event_at, received_at) VALUES (?, ?, ?, ?, ?)",
                (source_platform.strip(), event_id.strip(), "message_deleted", normalized_deleted_at, normalized_received_at),
            )
            if receipt.rowcount == 0:
                return None

            rows = self._db.execute(
                "SELECT record_id FROM record_source_index WHERE source_platform = ? AND source_id = ?",
                (source_platform.strip(), source_id.strip()),
            ).fetchall()
            record_ids = [row["record_id"] for row in rows]
            if self.fts_available and record_ids:
                self._db.executemany(
                    "DELETE FROM records_fts WHERE record_id = ?",
                    [(record_id,) for record_id in record_ids],
                )
            if record_ids:
                self._db.executemany(
                    "DELETE FROM records WHERE record_id = ?",
                    [(record_id,) for record_id in record_ids],
                )
            removed_count = len(record_ids)
            self._db.execute(
                "INSERT INTO source_tombstones "
                "(source_platform, source_id, event_id, deleted_at, source_uri) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(source_platform, source_id) DO UPDATE SET "
                "event_id = excluded.event_id, deleted_at = excluded.deleted_at, source_uri = excluded.source_uri",
                (source_platform.strip(), source_id.strip(), event_id.strip(), normalized_deleted_at, source_uri.strip()),
            )
        return removed_count

    def put_record(self, record: KnowledgeRecord) -> bool:
        """Insert once; source tombstones and immutable IDs are enforced atomically.

        Stale history pages cannot resurrect a source identifier after a verified
        deletion event. Identical retries and tombstoned sources return False.
        """
        self._db.execute("BEGIN IMMEDIATE")
        try:
            tombstone = self._db.execute(
                "SELECT 1 FROM source_tombstones WHERE source_platform = ? AND source_id = ?",
                (record.source_platform, record.source_id),
            ).fetchone()
            if tombstone is not None:
                self._db.rollback()
                return False

            retired = self._db.execute(
                "SELECT 1 FROM record_retention_tombstones WHERE record_id = ?", (record.record_id,)
            ).fetchone()
            if retired is not None:
                self._db.rollback()
                return False

            existing = self._db.execute(
                "SELECT fingerprint, data_json FROM records WHERE record_id = ?", (record.record_id,)
            ).fetchone()
            if existing:
                if existing["fingerprint"] != record.fingerprint:
                    raise RecordConflictError(
                        f"record_id {record.record_id!r} already exists with different content; create a new revision record."
                    )
                current = self._db.execute(
                    "SELECT expires_at FROM record_retention_index WHERE record_id = ?",
                    (record.record_id,),
                ).fetchone()
                current_expiry = current["expires_at"] if current else None
                incoming_expiry = record.expires_at
                # Re-imports may shorten a TTL but cannot extend an existing expiry.
                if current_expiry is None:
                    effective_expiry = incoming_expiry
                elif incoming_expiry is None:
                    effective_expiry = current_expiry
                else:
                    effective_expiry = min(current_expiry, incoming_expiry)
                if effective_expiry != current_expiry:
                    data = json.loads(existing["data_json"])
                    data["expires_at"] = effective_expiry
                    self._db.execute(
                        "UPDATE records SET data_json = ? WHERE record_id = ?",
                        (json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")), record.record_id),
                    )
                    if effective_expiry is not None:
                        self._db.execute(
                            "INSERT INTO record_retention_index(record_id, expires_at) VALUES (?, ?) "
                            "ON CONFLICT(record_id) DO UPDATE SET expires_at=excluded.expires_at",
                            (record.record_id, effective_expiry),
                        )
                self._db.commit()
                return False

            data_json = json.dumps(
                record.to_dict(), ensure_ascii=False, allow_nan=False,
                sort_keys=True, separators=(",", ":"),
            )
            self._db.execute(
                "INSERT INTO records(record_id, fingerprint, data_json, index_text) VALUES (?, ?, ?, ?)",
                (record.record_id, record.fingerprint, data_json, record.index_text),
            )
            self._db.execute(
                "INSERT INTO record_source_index(record_id, source_platform, source_id, sort_at, source_revision) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    record.record_id,
                    record.source_platform,
                    record.source_id,
                    record.observed_at or record.ingested_at,
                    record.source_revision or "",
                ),
            )
            if record.expires_at is not None:
                self._db.execute(
                    "INSERT INTO record_retention_index(record_id, expires_at) VALUES (?, ?)",
                    (record.record_id, record.expires_at),
                )
            if self.fts_available:
                self._db.execute(
                    "INSERT INTO records_fts(record_id, index_text) VALUES (?, ?)",
                    (record.record_id, record.index_text),
                )
            self._db.commit()
            return True
        except Exception:
            self._db.rollback()
            raise

    def _record(self, record_id: str, access: AccessContext) -> KnowledgeRecord | None:
        if self._is_expired(record_id):
            return None
        row = self._db.execute(
            "SELECT data_json FROM records WHERE record_id = ?", (record_id,)
        ).fetchone()
        if row is None:
            return None
        record = KnowledgeRecord.from_dict(json.loads(row["data_json"]))
        return record if access.can_read(record) else None

    def get_record(self, record_id: str, access: AccessContext) -> KnowledgeRecord | None:
        return self._record(record_id, access)

    def find_latest_source_record(
        self,
        source_platform: str,
        source_id: str,
        access: AccessContext,
        *,
        exclude_record_id: str | None = None,
    ) -> KnowledgeRecord | None:
        """Find the newest accessible revision through the indexed source key."""
        if not all(isinstance(value, str) and value.strip() for value in (source_platform, source_id)):
            raise ValueError("source_platform and source_id must be non-empty strings.")
        rows = self._db.execute(
            "SELECT r.data_json FROM record_source_index AS s "
            "JOIN records AS r ON r.record_id = s.record_id "
            "WHERE s.source_platform = ? AND s.source_id = ? "
            "AND (? IS NULL OR s.record_id != ?) "
            "ORDER BY s.sort_at DESC, s.source_revision DESC, s.record_id DESC",
            (source_platform, source_id, exclude_record_id, exclude_record_id),
        ).fetchall()
        for row in rows:
            record = KnowledgeRecord.from_dict(json.loads(row["data_json"]))
            if access.can_read(record) and not self._is_expired(record.record_id):
                return record
        return None

    def add_relation(
        self,
        source_id: str,
        predicate: str,
        target_id: str,
        source_uri: str,
        created_at: str,
    ) -> bool:
        if predicate not in RELATIONS:
            raise ValueError(f"predicate must be one of: {', '.join(sorted(RELATIONS))}.")
        if not all(isinstance(v, str) and v.strip() for v in (source_id, target_id, source_uri, created_at)):
            raise ValueError("relation endpoints, source_uri and created_at must be non-empty strings.")
        if source_id == target_id:
            raise ValueError("relation source and target must be different records.")
        if len(source_id.encode("utf-8")) > 512 or len(target_id.encode("utf-8")) > 512:
            raise ValueError("relation endpoint identifiers exceed the 512-byte limit.")
        if len(source_uri.encode("utf-8")) > 4096:
            raise ValueError("relation source_uri exceeds the 4096-byte limit.")
        try:
            parsed_created_at = datetime.fromisoformat(created_at.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("relation created_at must be an ISO-8601 timestamp.") from exc
        if parsed_created_at.tzinfo is None or parsed_created_at.utcoffset() is None:
            raise ValueError("relation created_at must include a timezone offset.")
        normalized_created_at = parsed_created_at.isoformat()
        if self._db.execute("SELECT 1 FROM records WHERE record_id = ?", (source_id,)).fetchone() is None:
            raise ValueError(f"unknown source record: {source_id}")
        if self._db.execute("SELECT 1 FROM records WHERE record_id = ?", (target_id,)).fetchone() is None:
            raise ValueError(f"unknown target record: {target_id}")
        with self._db:
            cursor = self._db.execute(
                "INSERT OR IGNORE INTO relations(source_id, predicate, target_id, source_uri, created_at) VALUES (?, ?, ?, ?, ?)",
                (source_id, predicate, target_id, source_uri.strip(), normalized_created_at),
            )
        return cursor.rowcount > 0

    def add_embedding(self, record_id: str, model_id: str, vector: Sequence[float]) -> None:
        if not isinstance(model_id, str) or not model_id.strip():
            raise ValueError("model_id must be a non-empty string.")
        if self._db.execute("SELECT 1 FROM records WHERE record_id = ?", (record_id,)).fetchone() is None:
            raise ValueError(f"unknown record: {record_id}")
        if not isinstance(vector, (list, tuple)) or not vector:
            raise ValueError("vector must be a non-empty list or tuple of numbers.")
        values: list[float] = []
        for value in vector:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("vector values must be finite numbers.")
            values.append(float(value))
        if not any(values):
            raise ValueError("zero vectors cannot be indexed.")
        blob = struct.pack(f"!{len(values)}d", *values)
        with self._db:
            self._db.execute(
                "INSERT INTO embeddings(record_id, model_id, dimensions, vector) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(record_id, model_id) DO UPDATE SET dimensions=excluded.dimensions, vector=excluded.vector",
                (record_id, model_id.strip(), len(values), blob),
            )

    @staticmethod
    def _terms(query: str) -> list[str]:
        terms: list[str] = []
        for term in _TOKEN_RE.findall(query.casefold()):
            if len(term) > 1 and term not in terms:
                terms.append(term)
        return terms[:32]

    def _visible_records(self, access: AccessContext, projects: set[str] | None) -> list[KnowledgeRecord]:
        cutoff = self._normalize_retention_now()
        rows = self._db.execute(
            "SELECT r.data_json FROM records AS r "
            "LEFT JOIN record_retention_index AS t ON t.record_id = r.record_id "
            "WHERE t.expires_at IS NULL OR t.expires_at > ?",
            (cutoff,),
        ).fetchall()
        visible: list[KnowledgeRecord] = []
        for row in rows:
            record = KnowledgeRecord.from_dict(json.loads(row["data_json"]))
            if access.can_read(record) and (projects is None or projects.intersection(record.projects)):
                visible.append(record)
        return visible

    def search_lexical(
        self,
        query: str,
        access: AccessContext,
        *,
        limit: int = 10,
        projects: Iterable[str] | None = None,
    ) -> list[tuple[KnowledgeRecord, float]]:
        terms = self._terms(query)
        if not terms or limit <= 0:
            return []
        project_set = set(projects) if projects is not None else None
        if self.fts_available:
            # OR maximizes recall; BM25 still ranks the strongest matches first.
            match = " OR ".join(f'"{term.replace(chr(34), chr(34) * 2)}"' for term in terms)
            rows = self._db.execute(
                "SELECT r.data_json, bm25(records_fts) AS rank "
                "FROM records_fts JOIN records r ON r.record_id = records_fts.record_id "
                "WHERE records_fts MATCH ? ORDER BY rank ASC",
                (match,),
            ).fetchall()
            hits: list[tuple[KnowledgeRecord, float]] = []
            for row in rows:
                record = KnowledgeRecord.from_dict(json.loads(row["data_json"]))
                if self._is_expired(record.record_id) or not access.can_read(record) or (project_set is not None and not project_set.intersection(record.projects)):
                    continue
                hits.append((record, float(row["rank"])))
                if len(hits) >= limit:
                    break
            return hits

        scored: list[tuple[KnowledgeRecord, float]] = []
        for record in self._visible_records(access, project_set):
            haystack = set(self._terms(record.index_text))
            overlap = len(set(terms).intersection(haystack))
            if overlap:
                scored.append((record, -float(overlap) / len(set(terms))))
        scored.sort(key=lambda item: (item[1], item[0].record_id))
        return scored[:limit]

    @staticmethod
    def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
        if len(left) != len(right):
            raise ValueError("query and indexed vectors have different dimensions.")
        dot = sum(a * b for a, b in zip(left, right, strict=True))
        left_norm = math.sqrt(sum(a * a for a in left))
        right_norm = math.sqrt(sum(b * b for b in right))
        if left_norm == 0 or right_norm == 0:
            raise ValueError("cosine similarity is undefined for zero vectors.")
        return dot / (left_norm * right_norm)

    def search_vectors(
        self,
        query_vector: Sequence[float],
        model_id: str,
        access: AccessContext,
        *,
        limit: int = 10,
        projects: Iterable[str] | None = None,
    ) -> list[tuple[KnowledgeRecord, float]]:
        if isinstance(query_vector, (str, bytes)) or not query_vector:
            raise ValueError("query_vector must be a non-empty numeric sequence.")
        q: list[float] = []
        for value in query_vector:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("query vector values must be finite numbers.")
            q.append(float(value))
        if not any(q):
            raise ValueError("zero query vectors cannot be searched.")
        project_set = set(projects) if projects is not None else None
        rows = self._db.execute(
            "SELECT e.record_id, e.dimensions, e.vector, r.data_json "
            "FROM embeddings e JOIN records r ON r.record_id = e.record_id WHERE e.model_id = ?",
            (model_id,),
        ).fetchall()
        scored: list[tuple[KnowledgeRecord, float]] = []
        for row in rows:
            if row["dimensions"] != len(q):
                raise ValueError(
                    f"embedding dimension mismatch for model {model_id!r}: "
                    f"expected {row['dimensions']}, received {len(q)}."
                )
            record = KnowledgeRecord.from_dict(json.loads(row["data_json"]))
            if self._is_expired(record.record_id) or not access.can_read(record) or (project_set is not None and not project_set.intersection(record.projects)):
                continue
            vector = struct.unpack(f"!{row['dimensions']}d", row["vector"])
            scored.append((record, self._cosine(q, vector)))
        scored.sort(key=lambda item: (-item[1], item[0].record_id))
        return scored[:limit]

    def _expand_relations(
        self,
        seed_ids: list[str],
        access: AccessContext,
        *,
        max_depth: int,
        max_results: int,
    ) -> list[tuple[KnowledgeRecord, tuple[str, ...], str]]:
        if max_depth <= 0 or max_results <= 0:
            return []
        queue = deque((record_id, 0, (), record_id) for record_id in seed_ids)
        visited = set(seed_ids)
        expanded: list[tuple[KnowledgeRecord, tuple[str, ...], str]] = []
        while queue and len(expanded) < max_results:
            current_id, depth, path, origin_id = queue.popleft()
            if depth >= max_depth:
                continue
            # shared-mechanism edges are symmetric. A discussion can be
            # navigated backwards from its parent as has_contribution, while
            # transfer/dependency edges remain directional.
            rows = self._db.execute(
                "SELECT target_id, predicate FROM relations WHERE source_id = ? "
                "UNION ALL "
                "SELECT source_id AS target_id, "
                "CASE WHEN predicate = 'discussed_in' THEN 'has_contribution' "
                "WHEN predicate = 'supersedes' THEN 'superseded_by' ELSE predicate END AS predicate "
                "FROM relations WHERE target_id = ? "
                "AND predicate IN ('shares_mechanism_with', 'discussed_in', 'supersedes') "
                "ORDER BY predicate, target_id",
                (current_id, current_id),
            ).fetchall()
            for row in rows:
                target_id = row["target_id"]
                if target_id in visited:
                    continue
                target = self._record(target_id, access)
                if target is None:
                    continue
                visited.add(target_id)
                next_path = (*path, row["predicate"])
                expanded.append((target, next_path, origin_id))
                queue.append((target_id, depth + 1, next_path, origin_id))
                if len(expanded) >= max_results:
                    break
        return expanded

    def search(
        self,
        query: str,
        access: AccessContext,
        *,
        query_vector: Sequence[float] | None = None,
        model_id: str | None = None,
        projects: Iterable[str] | None = None,
        limit: int = 10,
        relation_depth: int = 1,
        relation_slots: int = 2,
        rrf_k: int = 60,
    ) -> list[SearchHit]:
        """Hybrid lexical/vector retrieval plus separately-labelled graph expansion.

        Project/domain tags are descriptive. No project filter is applied unless
        explicitly requested, allowing cross-domain discoveries by default.
        """
        if limit < 0 or relation_depth < 0 or relation_slots < 0 or rrf_k < 1:
            raise ValueError("limit/relation_depth/relation_slots must be non-negative and rrf_k positive.")
        if limit == 0:
            return []
        lexical = self.search_lexical(query, access, limit=limit, projects=projects)
        semantic: list[tuple[KnowledgeRecord, float]] = []
        if query_vector is not None:
            if not model_id:
                raise ValueError("model_id is required when query_vector is supplied.")
            semantic = self.search_vectors(query_vector, model_id, access, limit=limit, projects=projects)

        scores: dict[str, float] = {}
        methods: dict[str, set[str]] = {}
        records: dict[str, KnowledgeRecord] = {}
        for method, ranked in (("lexical", lexical), ("semantic", semantic)):
            for rank, (record, _raw_score) in enumerate(ranked, start=1):
                records[record.record_id] = record
                scores[record.record_id] = scores.get(record.record_id, 0.0) + 1.0 / (rrf_k + rank)
                methods.setdefault(record.record_id, set()).add(method)

        direct = sorted(scores, key=lambda record_id: (-scores[record_id], record_id))
        # Reserve a small, explicit part of the result budget for associative
        # graph discovery so direct text matches cannot crowd it out.
        reserved_relation_slots = min(relation_slots, max(0, limit - 1))
        direct_limit = limit - reserved_relation_slots
        hits = [
            SearchHit(records[record_id], scores[record_id], tuple(sorted(methods[record_id])))
            for record_id in direct[:direct_limit]
        ]
        expanded = self._expand_relations(
            direct[: max(1, direct_limit)],
            access,
            max_depth=relation_depth,
            max_results=reserved_relation_slots,
        )
        hits.extend(
            SearchHit(record, 0.0, ("graph_expansion",), relation_path, related_from)
            for record, relation_path, related_from in expanded
        )
        return hits
