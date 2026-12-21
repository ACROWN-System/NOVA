import json
from pathlib import Path
import tempfile
import unittest

from NOVA.knowledge_intelligence.ingest_slack import (
    load_checkpoint,
    save_checkpoint,
)


class SlackCliCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "slack-checkpoint.json"

    def test_atomic_checkpoint_save_and_load(self):
        content = json.dumps({
            "schema_version": 1,
            "resource_fingerprint": "abc",
            "completed": ["history:C123ABC456"],
            "cursors": {},
        })
        save_checkpoint(self.path, content)
        self.assertEqual(json.loads(load_checkpoint(self.path)), json.loads(content))
        self.assertFalse(self.path.with_name(self.path.name + ".tmp").exists())

    def test_missing_checkpoint_starts_without_checkpoint(self):
        self.assertIsNone(load_checkpoint(self.path))

    def test_oversized_and_empty_checkpoints_are_rejected(self):
        self.path.write_text(" ", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "empty"):
            load_checkpoint(self.path)
        with self.assertRaisesRegex(ValueError, "oversized"):
            save_checkpoint(self.path, "x" * (33 * 1024))

    def test_invalid_checkpoint_is_not_saved(self):
        with self.assertRaisesRegex(ValueError, "valid JSON"):
            save_checkpoint(self.path, "{bad")
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
