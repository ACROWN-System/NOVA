import json
import tempfile
import unittest
from pathlib import Path

from NOVA.knowledge_intelligence.ingest_github import load_checkpoint, save_checkpoint


class GitHubIngestionCommandTests(unittest.TestCase):
    def test_missing_checkpoint_starts_an_explicit_full_scan(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state" / "checkpoint.json"
            self.assertIsNone(load_checkpoint(path))

    def test_checkpoint_write_is_readable_and_replacement_is_atomic(self):
        value = {
            "schema_version": 1,
            "repository": "ACROWN-System/NOVA",
            "streams": {"issues": "2026-12-21T10:00:00Z"},
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "checkpoint.json"
            save_checkpoint(path, json.dumps(value))
            self.assertEqual(json.loads(load_checkpoint(path)), value)

            replacement = {
                "schema_version": 1,
                "repository": "ACROWN-System/NOVA",
                "streams": {"issues": "2026-12-21T11:00:00Z"},
            }
            save_checkpoint(path, json.dumps(replacement))
            self.assertEqual(json.loads(load_checkpoint(path)), replacement)
            self.assertEqual(
                [item.name for item in path.parent.iterdir()],
                ["checkpoint.json"],
            )

    def test_empty_or_malformed_existing_checkpoint_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint.json"
            path.write_text("", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "empty"):
                load_checkpoint(path)

            path.write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "valid JSON"):
                load_checkpoint(path)

    def test_checkpoint_saver_rejects_invalid_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint.json"
            with self.assertRaises(ValueError):
                save_checkpoint(path, "not-json")
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
