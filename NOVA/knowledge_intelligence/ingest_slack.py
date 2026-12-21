"""Explicit local CLI for bounded, read-only Slack conversation ingestion."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import os
import sys
import tempfile
from .slack_source import (
    SlackConversationRef,
    SlackSourceAdapter,
    SlackThreadRef,
    UrllibSlackTransport,
)
from .store import SQLiteKnowledgeStore
from .ingest import ingest_from_adapter
from .slack_source import MAX_CHECKPOINT_BYTES


def _same_file(first: Path, second: Path) -> bool:
    if first.resolve() == second.resolve():
        return True
    try:
        return os.path.samefile(first, second)
    except (FileNotFoundError, OSError):
        return False


def load_checkpoint(path: Path) -> str | None:
    if not path.exists():
        return None
    if path.stat().st_size > MAX_CHECKPOINT_BYTES:
        raise RuntimeError(f"Slack checkpoint exceeds the {MAX_CHECKPOINT_BYTES}-byte limit.")
    content = path.read_text(encoding="utf-8")
    if not content.strip():
        raise RuntimeError("Slack checkpoint is empty.")
    return content


def save_checkpoint(path: Path, content: str) -> None:
    if not isinstance(content, str) or len(content.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Slack checkpoint is invalid or oversized.")
    try:
        parsed = json.loads(content)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Slack checkpoint is not valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Slack checkpoint must be a JSON object.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _parse_ref(value: str) -> SlackConversationRef:
    try:
        conversation_id, conversation_type = value.split(":", 1)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("conversation must be ID:TYPE.") from exc
    try:
        return SlackConversationRef(conversation_id, conversation_type)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _parse_thread(value: str) -> SlackThreadRef:
    try:
        conversation_id, message_ts = value.split(":", 1)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("thread must be CHANNEL_ID:MESSAGE_TS.") from exc
    try:
        return SlackThreadRef(conversation_id, message_ts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Import an explicitly allowlisted, bounded Slack time window into a local NOVA SQLite store."
    )
    parser.add_argument("--conversation", action="append", type=_parse_ref, default=[], metavar="ID:TYPE")
    parser.add_argument("--thread", action="append", type=_parse_thread, default=[], metavar="CHANNEL_ID:MESSAGE_TS")
    parser.add_argument("--oldest", required=True, help="Lower bound as a Slack epoch timestamp or timezone-aware ISO-8601.")
    parser.add_argument("--latest", help="Optional upper bound as a Slack epoch timestamp or timezone-aware ISO-8601.")
    parser.add_argument("--workspace-id")
    parser.add_argument("--provider-scope", action="append", default=[], help="Verified provider OAuth scope; repeat for each scope.")
    parser.add_argument(
        "--retention-days",
        type=int,
        help="Optional local retention TTL in whole days (1–3650); omitted means no automatic expiry.",
    )
    parser.add_argument("--database", default="./nova-knowledge.sqlite3")
    parser.add_argument("--checkpoint", default="./nova-slack-checkpoint.json")
    parser.add_argument("--token-env", default="SLACK_TOKEN", help="Environment variable containing the explicit Slack user token.")
    parser.add_argument(
        "--max-requests",
        type=int,
        default=1,
        help="Requests per invocation. Keep at 1 unless Slack confirms a higher applicable tier for this app.",
    )
    parser.add_argument(
        "--minimum-request-interval-seconds",
        type=float,
        default=60.0,
        help="Minimum interval across all invocations. Set to 0 only with --verified-tier3.",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=15,
        help="Messages per API response (maximum 15 by default; up to 999 with --verified-tier3).",
    )
    parser.add_argument(
        "--verified-tier3",
        action="store_true",
        help="Assert that Slack has confirmed this app is internal or Marketplace Tier 3; permits larger pages and a zero request interval.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.conversation and not args.thread:
        parser.error("Provide at least one --conversation or --thread.")
    if not args.provider_scope:
        parser.error("Provide the exact --provider-scope values granted to the Slack token.")
    if args.retention_days is not None and not 1 <= args.retention_days <= 3650:
        parser.error("--retention-days must be between 1 and 3650.")
    database = Path(args.database).expanduser()
    checkpoint = Path(args.checkpoint).expanduser()
    if _same_file(database, checkpoint):
        parser.error("Database and checkpoint paths must be different.")

    adapter = None
    try:
        transport = UrllibSlackTransport.from_environment(args.token_env)
        adapter = SlackSourceAdapter(
            args.conversation,
            threads=args.thread,
            oldest=args.oldest,
            latest=args.latest,
            workspace_id=args.workspace_id,
            transport=transport,
            granted_provider_scopes=args.provider_scope,
            max_requests_per_run=args.max_requests,
            minimum_request_interval_seconds=args.minimum_request_interval_seconds,
            page_size=args.page_size,
            verified_tier3=args.verified_tier3,
            retention_seconds=args.retention_days * 86400 if args.retention_days is not None else None,
        )
        saved = load_checkpoint(checkpoint)
        with SQLiteKnowledgeStore(str(database)) as store:
            result = ingest_from_adapter(adapter, store, checkpoint=saved)
        if result.checkpoint_after is not None:
            save_checkpoint(checkpoint, result.checkpoint_after)
        print(json.dumps({
            "inserted": result.inserted,
            "unchanged": result.unchanged,
            "relations_inserted": result.relations_inserted,
            "complete_scan": result.complete_scan,
            "request_budget": args.max_requests,
        }, sort_keys=True))
        return 0 if result.complete_scan else 2
    except (OSError, RuntimeError, ValueError, PermissionError) as exc:
        if adapter is not None and adapter.checkpoint_after is not None:
            try:
                save_checkpoint(checkpoint, adapter.checkpoint_after)
            except (OSError, RuntimeError, ValueError):
                pass
        print(f"Slack ingestion failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
