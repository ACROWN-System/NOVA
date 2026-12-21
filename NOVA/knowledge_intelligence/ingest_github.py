"""Command-line runner for explicit, read-only GitHub knowledge ingestion.

Run from the repository root. Repeat the same command when it exits with status 2
and reports an incomplete scan; the saved cursor resumes the next page:
    python -m NOVA.knowledge_intelligence.ingest_github --repository OWNER/REPO \
        --database ./nova-knowledge.sqlite3 --checkpoint ./nova-github-checkpoint.json

A page-capped run exits with status 2 after saving a safe continuation cursor.
Run the same command again to resume. It exits with status 0 when all streams
complete. A transport or parsing failure exits with status 1 and leaves the
previous checkpoint untouched.

Credentials are read only when UrllibGitHubTransport.from_environment() is
explicitly called by this command. The module never writes to GitHub.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Sequence

from .github_source import (
    MAX_CHECKPOINT_BYTES,
    GitHubAPIError,
    GitHubSourceAdapter,
    UrllibGitHubTransport,
)
from .ingest import ingest_from_adapter
from .store import SQLiteKnowledgeStore
from .local_store import open_local_knowledge_store


def load_checkpoint(path: Path) -> str | None:
    """Load a previously saved opaque checkpoint; fail closed if it is malformed."""
    if not path.exists():
        return None
    try:
        if path.stat().st_size > MAX_CHECKPOINT_BYTES:
            raise RuntimeError(
                f"Checkpoint file exceeds the {MAX_CHECKPOINT_BYTES}-byte limit."
            )
        content = path.read_text(encoding="utf-8")
    except OSError:
        raise RuntimeError("Checkpoint file could not be read.") from None
    if len(content.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
        raise RuntimeError(
            f"Checkpoint file exceeds the {MAX_CHECKPOINT_BYTES}-byte limit."
        )
    if not content.strip():
        raise RuntimeError("Checkpoint file is empty; inspect it rather than silently restarting.")
    try:
        parsed = json.loads(content)
    except (json.JSONDecodeError, RecursionError):
        raise RuntimeError("Checkpoint file does not contain valid JSON.") from None
    if not isinstance(parsed, dict):
        raise RuntimeError("Checkpoint file must contain a JSON object.")
    return content


def save_checkpoint(path: Path, checkpoint: str) -> None:
    """Atomically replace the checkpoint file after a safe ingestion batch."""
    if not isinstance(checkpoint, str) or len(checkpoint.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Refusing to save an oversized or invalid checkpoint.")
    try:
        parsed = json.loads(checkpoint)
    except (json.JSONDecodeError, RecursionError):
        raise ValueError("Refusing to save an invalid checkpoint.") from None
    if not isinstance(parsed, dict):
        raise ValueError("Refusing to save a non-object checkpoint.")

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as temporary:
            temporary_name = temporary.name
            temporary.write(json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_name, path)
        temporary_name = None
    except OSError:
        raise RuntimeError("Checkpoint could not be saved atomically.") from None
    finally:
        if temporary_name is not None:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read GitHub repository issues and comments into NOVA's local knowledge store."
    )
    parser.add_argument("--repository", required=True, help="GitHub repository in OWNER/REPO form.")
    parser.add_argument("--database", required=True, type=Path, help="Local SQLite database path.")
    parser.add_argument("--checkpoint", required=True, type=Path, help="Local checkpoint JSON path.")
    parser.add_argument(
        "--scope",
        action="append",
        dest="scopes",
        help="Required access scope for ingested records. Repeat to require multiple scopes. Defaults to owner:private.",
    )
    parser.add_argument(
        "--domain",
        default="software-development",
        help="Domain tag for retrieved records (default: software-development).",
    )
    parser.add_argument(
        "--max-pages-per-stream",
        type=int,
        default=20,
        help="Maximum GitHub API pages per stream (default: 20). Page-capped scans save a continuation cursor without advancing the source watermark.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=20.0,
        help="GitHub API request timeout in seconds (default: 20).",
    )
    parser.add_argument(
        "--max-response-bytes",
        type=int,
        default=8 * 1024 * 1024,
        help="Maximum bytes accepted from one GitHub API page (default: 8 MiB).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.database.resolve() == args.checkpoint.resolve():
        print("Database and checkpoint must use different paths.", file=sys.stderr)
        return 2

    try:
        checkpoint = load_checkpoint(args.checkpoint)
        args.database.parent.mkdir(parents=True, exist_ok=True)
        transport = UrllibGitHubTransport.from_environment(
            timeout_seconds=args.timeout,
            max_response_bytes=args.max_response_bytes,
        )
        adapter = GitHubSourceAdapter(
            args.repository,
            transport=transport,
            required_scopes=tuple(args.scopes or ("owner:private",)),
            domain=args.domain,
            max_pages_per_stream=args.max_pages_per_stream,
        )
        with open_local_knowledge_store(args.database) as store:
            result = ingest_from_adapter(adapter, store, checkpoint=checkpoint)

        checkpoint_saved = False
        if result.checkpoint_after is not None:
            save_checkpoint(args.checkpoint, result.checkpoint_after)
            checkpoint_saved = True

        print(
            json.dumps(
                {
                    "repository": args.repository,
                    "inserted": result.inserted,
                    "unchanged": result.unchanged,
                    "relations_inserted": result.relations_inserted,
                    "complete_scan": result.complete_scan,
                    "checkpoint_saved": checkpoint_saved,
                    "database": str(args.database),
                },
                sort_keys=True,
            )
        )
        return 0 if result.complete_scan is True else 2
    except (GitHubAPIError, OSError, RuntimeError, ValueError) as exc:
        print(
            json.dumps(
                {"error_type": type(exc).__name__, "detail": str(exc)},
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
