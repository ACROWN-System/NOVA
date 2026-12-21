"""One-time, read-only discovery of Slack DM IDs for later explicit selection."""

from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path
import sys
import tempfile

from .slack_discovery import discover_direct_conversations
from .slack_source import UrllibSlackTransport


def _write_json_atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n",
            prefix=f".{path.name}.", suffix=".tmp", dir=path.parent, delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            try:
                temporary.unlink()
            except OSError:
                pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="List DM/MPIM conversation IDs only; this command does not read messages."
    )
    credentials = parser.add_mutually_exclusive_group()
    credentials.add_argument("--token-env", default="SLACK_TOKEN",
                             help="Environment variable holding the Slack user token.")
    credentials.add_argument("--prompt-token", action="store_true",
                             help="Prompt for the Slack user token without echoing or saving it.")
    parser.add_argument("--provider-scope", action="append", default=[],
                        help="Verified user-token scope; repeat for im:read and mpim:read.")
    parser.add_argument("--no-group-dms", action="store_true",
                        help="Discover one-to-one DMs only; omit group DMs.")
    parser.add_argument("--limit", type=int, default=100, help="One page only; maximum 100 conversations.")
    parser.add_argument("--cursor", help="Optional exact next_cursor from the previous discovery result.")
    parser.add_argument("--output", type=Path, help="Optional local JSON file for the metadata-only result.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.provider_scope:
        parser.error("Provide --provider-scope im:read and, unless --no-group-dms, mpim:read.")
    try:
        if args.prompt_token:
            token = getpass.getpass("Slack user token (input hidden): ")
            transport = UrllibSlackTransport(token)
        else:
            transport = UrllibSlackTransport.from_environment(args.token_env)
        result = discover_direct_conversations(
            transport,
            args.provider_scope,
            include_group_dms=not args.no_group_dms,
            limit=args.limit,
            cursor=args.cursor,
        )
        output = result.to_dict()
        output["metadata_only"] = True
        output["message_history_read"] = False
        if args.output:
            _write_json_atomic(args.output.expanduser(), output)
        print(json.dumps(output, ensure_ascii=False, sort_keys=True))
        return 0
    except (OSError, RuntimeError, ValueError, PermissionError) as exc:
        print(f"Slack DM discovery failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
