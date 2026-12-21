"""Dry-run-first local expiry maintenance for NOVA's SQLite knowledge store."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .store import SQLiteKnowledgeStore
from .local_store import open_local_knowledge_store


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Preview or purge expired records from a local NOVA SQLite store."
    )
    parser.add_argument("--database", required=True, help="Existing local SQLite database path.")
    parser.add_argument("--limit", type=int, default=500, help="Maximum rows to purge with --apply (1–10000).")
    parser.add_argument(
        "--apply", action="store_true",
        help="Actually purge expired records. Without this flag the command is read-only.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    database = Path(args.database).expanduser()
    if not database.exists() or not database.is_file():
        raise SystemExit("Database path must point to an existing local file.")
    try:
        with open_local_knowledge_store(database) as store:
            expired = store.count_expired()
            purged = store.purge_expired(limit=args.limit) if args.apply else 0
        print(json.dumps({
            "mode": "apply" if args.apply else "dry_run",
            "expired_before_cleanup": expired,
            "purged": purged,
        }, sort_keys=True))
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"Retention maintenance failed: {type(exc).__name__}: {exc}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
