"""Tests for the explicit local GitHub ingestion command."""

import json
from pathlib import Path
import tempfile
import unittest

from NOVA.knowledge_intelligence.github_source import MAX_CHECKPOINT_BYTES
from NOVA.knowledge_intelligence.ingest_github import load_checkpoint, save_checkpoint


class GitHubIngestionCliCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.path = self.root / "checkpoint.json"

    def checkpoint(self, page="2"):
        return json.dumps(
            {
                "schema_version": 2,
                "repository": "ACROWN-System/NOVA",
                "streams": {"issues": "2026-12-20T10:00:00Z"},
                "continuations": {"issues": {"page": page}},
            },
            sort_keys=True,
            separators=(",", ":"),
        )

    def test_checkpoint_save_and_load_round_trip_and_replace_atomically(self):
        first = self.checkpoint("2")
        save_checkpoint(self.path, first)
        loaded_first = load_checkpoint(self.path)
        self.assertEqual(json.loads(loaded_first), json.loads(first))

        second = self.checkpoint("3")
        save_checkpoint(self.path, second)
        loaded_second = load_checkpoint(self.path)
        self.assertEqual(json.loads(loaded_second), json.loads(second))
        self.assertFalse(any(path.suffix == ".tmp" for path in self.root.iterdir()))

    def test_missing_checkpoint_means_first_run(self):
        self.assertIsNone(load_checkpoint(self.path))

    def test_empty_invalid_and_non_object_checkpoints_fail_closed(self):
        self.path.write_text("", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "empty"):
            load_checkpoint(self.path)

        self.path.write_text("{not-json", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "valid JSON"):
            load_checkpoint(self.path)

        self.path.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "JSON object"):
            load_checkpoint(self.path)

    def test_oversized_checkpoint_is_rejected_before_loading_or_saving(self):
        self.path.write_text(" " * (MAX_CHECKPOINT_BYTES + 1), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "exceeds"):
            load_checkpoint(self.path)

        with self.assertRaisesRegex(ValueError, "oversized"):
            save_checkpoint(self.path, " " * (MAX_CHECKPOINT_BYTES + 1))

    def test_invalid_checkpoint_is_not_saved(self):
        with self.assertRaisesRegex(ValueError, "invalid checkpoint"):
            save_checkpoint(self.path, "{not-json")
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
