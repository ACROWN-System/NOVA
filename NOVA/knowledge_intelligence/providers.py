"""Provider interfaces for optional semantic embedding generation.

The core never makes network calls. A provider adapter must be supplied by the
caller, and the caller is responsible for ensuring every submitted record is
eligible for that provider under the applicable privacy and consent policy.
"""

from __future__ import annotations

from typing import Protocol, Sequence


class EmbeddingProvider(Protocol):
    """Compatible embedding interface for future local or hosted model adapters."""

    @property
    def model_id(self) -> str:
        ...

    @property
    def dimensions(self) -> int:
        ...

    def embed_documents(self, texts: Sequence[str]) -> Sequence[Sequence[float]]:
        """Return one vector per document, preserving input order."""
        ...

    def embed_query(self, text: str) -> Sequence[float]:
        """Return a query vector compatible with this provider's document vectors."""
        ...
