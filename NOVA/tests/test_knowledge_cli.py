import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from NOVA.knowledge_intelligence.cli import main
from NOVA.knowledge_intelligence.records import KnowledgeRecord
from NOVA.knowledge_intelligence.store import SQLiteKnowledgeStore


class KnowledgeConsoleTests(unittest.TestCase):
    def test_init_and_status_create_local_store_with_metadata_only_status(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / ".nova" / "knowledge.sqlite3"
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(["init", "--database", str(database)]), 0)
                self.assertEqual(main(["status", "--database", str(database)]), 0)
            values = [json.loads(line) for line in output.getvalue().splitlines()]
            self.assertTrue(database.exists())
            self.assertEqual(values[0]["status"], "initialized")
            self.assertEqual(values[1]["status"], "ready")
            self.assertEqual(values[1]["records"], 0)
            self.assertEqual(values[0]["encryption_at_rest"], os.name == "nt")
            self.assertEqual(values[1]["encryption_at_rest"], os.name == "nt")
            self.assertEqual(
                values[1]["encryption_mode"],
                "windows_dpapi_user" if os.name == "nt" else "plaintext",
            )

    def test_status_reports_missing_store_without_creating_it(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "missing.sqlite3"
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(["status", "--database", str(database)]), 0)
            self.assertFalse(database.exists())
            self.assertEqual(json.loads(output.getvalue())["status"], "not_initialized")

    def test_search_defaults_to_owner_private_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "knowledge.sqlite3"
            with SQLiteKnowledgeStore(str(database)) as store:
                private = KnowledgeRecord(
                    record_id="private-one", kind="conversation", status="observed",
                    source_platform="test", source_id="private-one",
                    source_uri="https://example.invalid/private-one",
                    ingested_at="2026-12-20T00:00:00Z",
                    payload={"text_excerpt":"private operational signal"},
                )
                other = KnowledgeRecord(
                    record_id="other-one", kind="conversation", status="observed",
                    source_platform="test", source_id="other-one",
                    source_uri="https://example.invalid/other-one",
                    ingested_at="2026-12-20T00:00:00Z",
                    required_scopes=("project:other",),
                    payload={"text_excerpt":"private operational signal"},
                )
                store.put_record(private)
                store.put_record(other)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main([
                    "search", "operational signal", "--database", str(database),
                ]), 0)
            result = json.loads(output.getvalue())
            ids = [item["record"]["record_id"] for item in result["results"]]
            self.assertEqual(ids, ["private-one"])

    def test_platform_subcommand_options_are_forwarded_without_reordering(self):
        from NOVA.knowledge_intelligence.cli import build_parser

        parser = build_parser()
        expected = [
            "--prompt-token",
            "--provider-scope", "im:read",
            "--provider-scope", "mpim:read",
            "--no-group-dms",
        ]
        args, passthrough = parser.parse_known_args(["discover-slack", *expected])
        self.assertEqual(args.command, "discover-slack")
        self.assertEqual(passthrough, expected)

        import_args = [
            "--conversation", "D123ABC456:im",
            "--oldest", "2026-12-01T00:00:00Z",
            "--provider-scope", "im:history",
            "--prompt-token",
        ]
        args, passthrough = parser.parse_known_args(["import-slack", *import_args])
        self.assertEqual(args.command, "import-slack")
        self.assertEqual(passthrough, import_args)

    def test_unified_cli_forwards_discover_and_import_options_to_platform_commands(self):
        from NOVA.knowledge_intelligence.cli import main as nova_main

        discover_args = [
            "--prompt-token", "--provider-scope", "im:read",
            "--provider-scope", "mpim:read",
        ]
        with patch("NOVA.knowledge_intelligence.discover_slack.main", return_value=0) as discover:
            self.assertEqual(nova_main(["discover-slack", *discover_args]), 0)
        discover.assert_called_once_with(discover_args)

        import_args = [
            "--conversation", "D123ABC456:im",
            "--oldest", "2026-12-01T00:00:00Z",
            "--provider-scope", "im:history",
            "--prompt-token",
        ]
        with patch("NOVA.knowledge_intelligence.ingest_slack.main", return_value=0) as importer:
            self.assertEqual(nova_main(["import-slack", *import_args]), 0)
        importer.assert_called_once_with(import_args)

    def test_unknown_options_are_not_silently_accepted_by_local_search(self):
        from NOVA.knowledge_intelligence.cli import build_parser

        args, passthrough = build_parser().parse_known_args(["search", "privacy", "--unknown"])
        self.assertEqual(args.command, "search")
        self.assertEqual(passthrough, ["--unknown"])


if __name__ == "__main__":
    unittest.main()
