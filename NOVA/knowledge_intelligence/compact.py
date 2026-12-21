"""Versioned compact wire representation for machine-to-machine context."""

from __future__ import annotations

import json
from typing import Any

from .records import KnowledgeRecord


FORMAT_ID = "NKR2"
LEGACY_FORMAT_ID = "NKR1"


def encode_compact(record: KnowledgeRecord) -> str:
    """Encode a record as a stable positional envelope, not prose documentation."""
    row: list[Any] = [
        FORMAT_ID,
        record.record_id,
        record.kind,
        record.status,
        record.source_platform,
        record.source_id,
        record.source_uri,
        record.source_revision,
        record.observed_at,
        record.ingested_at,
        record.actor_ref,
        list(record.domains),
        list(record.projects),
        list(record.concepts),
        list(record.required_scopes),
        record.to_dict()["payload"],
        list(record.evidence_refs),
        record.expires_at,
    ]
    return json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=False)


def decode_compact(encoded: str) -> KnowledgeRecord:
    if not isinstance(encoded, str):
        raise ValueError("encoded record must be a string.")
    try:
        row = json.loads(encoded)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("encoded record is not valid compact JSON.") from exc
    if not isinstance(row, list):
        raise ValueError("encoded record has an unsupported format or field count.")
    if row[0] == LEGACY_FORMAT_ID and len(row) == 17:
        fields = (
            "record_id", "kind", "status", "source_platform", "source_id", "source_uri",
            "source_revision", "observed_at", "ingested_at", "actor_ref", "domains", "projects",
            "concepts", "required_scopes", "payload", "evidence_refs",
        )
    elif row[0] == FORMAT_ID and len(row) == 18:
        fields = (
            "record_id", "kind", "status", "source_platform", "source_id", "source_uri",
            "source_revision", "observed_at", "ingested_at", "actor_ref", "domains", "projects",
            "concepts", "required_scopes", "payload", "evidence_refs", "expires_at",
        )
    else:
        raise ValueError("encoded record has an unsupported format or field count.")
    return KnowledgeRecord.from_dict(dict(zip(fields, row[1:], strict=True)))
