"""NOVA's source-independent, cross-domain knowledge intelligence core."""

from .compact import decode_compact, encode_compact
from .ingest import IngestResult, KnowledgeSourceAdapter, ingest_from_adapter, ingest_records
from .providers import EmbeddingProvider
from .records import AccessContext, KnowledgeRecord
from .store import RecordConflictError, SearchHit, SQLiteKnowledgeStore

__all__ = [
    "AccessContext",
    "EmbeddingProvider",
    "IngestResult",
    "KnowledgeRecord",
    "KnowledgeSourceAdapter",
    "RecordConflictError",
    "SearchHit",
    "SQLiteKnowledgeStore",
    "decode_compact",
    "encode_compact",
    "ingest_from_adapter",
    "ingest_records",
]
