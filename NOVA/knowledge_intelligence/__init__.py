"""NOVA's source-independent, cross-domain knowledge intelligence core."""

from .compact import decode_compact, encode_compact
from .ingest import IngestResult, KnowledgeRelation, KnowledgeSourceAdapter, ingest_from_adapter, ingest_records
from .github_source import GitHubAPIError, GitHubPage, GitHubSourceAdapter, GitHubTransport, UrllibGitHubTransport
from .providers import EmbeddingProvider
from .records import AccessContext, KnowledgeRecord
from .store import RecordConflictError, SearchHit, SQLiteKnowledgeStore

__all__ = [
    "AccessContext",
    "EmbeddingProvider",
    "GitHubAPIError",
    "GitHubPage",
    "GitHubSourceAdapter",
    "GitHubTransport",
    "IngestResult",
    "KnowledgeRecord",
    "KnowledgeRelation",
    "KnowledgeSourceAdapter",
    "RecordConflictError",
    "SearchHit",
    "SQLiteKnowledgeStore",
    "UrllibGitHubTransport",
    "decode_compact",
    "encode_compact",
    "ingest_from_adapter",
    "ingest_records",
]
