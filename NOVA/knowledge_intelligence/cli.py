"""Unified local command surface for NOVA knowledge operations.

Run from the repository root:
    python -m NOVA.knowledge_intelligence.cli --help

The default database lives under the current user's home directory, outside
the Git working tree. This command surface does not start a network service.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from .records import AccessContext
from .store import SQLiteKnowledgeStore
from .local_store import open_local_knowledge_store

DEFAULT_DATA_DIR = Path.home() / ".nova"
DEFAULT_DATABASE = DEFAULT_DATA_DIR / "knowledge.sqlite3"


def _add_passthrough(subparsers, name: str, help_text: str):
    # Options for these platform-specific commands belong to their own parser.
    # main() uses parse_known_args and forwards the untouched remainder.
    return subparsers.add_parser(name, help=help_text, add_help=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Local, explicit NOVA knowledge operations. No daemon or paid service is started."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Create the local database and user data directory.")
    init_parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)

    status_parser = subparsers.add_parser("status", help="Show local knowledge-store counts and readiness.")
    status_parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)

    search_parser = subparsers.add_parser("search", help="Search authorised local knowledge records.")
    search_parser.add_argument("query", help="Text to search for.")
    search_parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    search_parser.add_argument("--scope", action="append", dest="scopes",
                               default=["owner:private"], help="Access scope; repeat to add scopes.")
    search_parser.add_argument("--project", action="append", default=None)
    search_parser.add_argument("--limit", type=int, default=10)
    search_parser.add_argument("--relation-depth", type=int, default=1)
    search_parser.add_argument("--json", action="store_true", help="Print full matched record payloads.")

    _add_passthrough(subparsers, "discover-slack", "Discover DM IDs only; does not read messages.")
    _add_passthrough(subparsers, "import-slack", "Import an explicitly selected, bounded Slack window.")
    _add_passthrough(subparsers, "import-github", "Import a bounded, read-only GitHub repository window.")
    _add_passthrough(subparsers, "maintain", "Preview expired records or purge them with --apply.")
    return parser


def _init_database(database: Path) -> int:
    path = database.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open_local_knowledge_store(path) as store:
        encryption_mode = store.encryption_mode
    if os.name != "nt":
        try:
            path.chmod(0o600)
            path.parent.chmod(0o700)
        except OSError:
            pass
    print(json.dumps({
        "status": "initialized",
        "database": str(path),
        "directory": str(path.parent),
        "file_permissions": "owner-only-requested" if os.name != "nt" else "inherited-user-profile-acl-not-independently-verified",
        "encryption_at_rest": encryption_mode != "plaintext",
        "encryption_mode": encryption_mode,
    }, sort_keys=True))
    return 0


def _status(database: Path) -> int:
    path = database.expanduser().resolve()
    if not path.exists():
        print(json.dumps({
            "status": "not_initialized",
            "database": str(path),
            "records": 0,
            "message": "Run the init command or import a source to create the store.",
        }, sort_keys=True))
        return 0
    with open_local_knowledge_store(path) as store:
        record_count = store._db.execute("SELECT COUNT(*) FROM records").fetchone()[0]
        by_platform = {
            row["source_platform"]: row["total"]
            for row in store._db.execute(
                "SELECT source_platform, COUNT(*) AS total "
                "FROM record_source_index GROUP BY source_platform ORDER BY source_platform"
            ).fetchall()
        }
        expired = store.count_expired()
        fts_available = store.fts_available
        encryption_mode = store.encryption_mode
    print(json.dumps({
        "status": "ready",
        "database": str(path),
        "records": record_count,
        "expired_records": expired,
        "full_text_search": fts_available,
        "records_by_platform": by_platform,
        "encryption_at_rest": encryption_mode != "plaintext",
        "encryption_mode": encryption_mode,
    }, sort_keys=True))
    return 0


def _search(args) -> int:
    if isinstance(args.limit, bool) or not 1 <= args.limit <= 100:
        raise ValueError("--limit must be between 1 and 100.")
    if isinstance(args.relation_depth, bool) or not 0 <= args.relation_depth <= 3:
        raise ValueError("--relation-depth must be between 0 and 3.")
    path = args.database.expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Knowledge database does not exist: {path}. Run init first.")
    access = AccessContext(frozenset(args.scopes))
    with open_local_knowledge_store(path) as store:
        hits = store.search(
            args.query,
            access,
            projects=args.project,
            limit=args.limit,
            relation_depth=args.relation_depth,
        )
    rows = []
    for hit in hits:
        record = hit.record.to_dict()
        if not args.json:
            payload = record["payload"]
            preview = payload.get("text_excerpt") or payload.get("body_excerpt") or payload.get("title")
            record = {
                "record_id": record["record_id"],
                "source_platform": record["source_platform"],
                "source_uri": record["source_uri"],
                "status": record["status"],
                "observed_at": record["observed_at"],
                "preview": preview,
            }
        rows.append({
            "record": record,
            "score": hit.score,
            "methods": list(hit.methods),
            "relation_path": list(hit.relation_path),
            "related_from": hit.related_from,
        })
    print(json.dumps({
        "query": args.query,
        "result_count": len(rows),
        "results": rows,
    }, ensure_ascii=False, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args, passthrough = parser.parse_known_args(argv)
    if passthrough and args.command not in {
        "discover-slack", "import-slack", "import-github", "maintain",
    }:
        parser.error("unrecognized arguments: " + " ".join(passthrough))
    try:
        if args.command == "init":
            return _init_database(args.database)
        if args.command == "status":
            return _status(args.database)
        if args.command == "search":
            return _search(args)
        if args.command == "discover-slack":
            from .discover_slack import main as discover_main
            return discover_main(passthrough)
        if args.command == "import-slack":
            from .ingest_slack import main as slack_main
            return slack_main(passthrough)
        if args.command == "import-github":
            from .ingest_github import main as github_main
            return github_main(passthrough)
        if args.command == "maintain":
            from .maintenance import main as maintenance_main
            forwarded = list(passthrough)
            if "--database" not in forwarded:
                forwarded.extend(["--database", str(DEFAULT_DATABASE)])
            return maintenance_main(forwarded)
        parser.error("Unsupported local command.")
    except (OSError, RuntimeError, ValueError, PermissionError) as exc:
        print(f"NOVA local command failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
