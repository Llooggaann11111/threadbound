from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from threadbound_app.integrations.forge_bot_bridge import ForgeBotBridge, compact_report


class ForgeBotIntegrationTest(unittest.TestCase):
    def test_bridge_inspects_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "app.py").write_text('print("hello")\n', encoding="utf-8")

            report = ForgeBotBridge(root=root, use_ai=False).inspect()
            compact = compact_report(report)

            self.assertEqual(report["source"], "vendored-forge-bot")
            self.assertEqual(compact["scanned_files"], 1)
            self.assertIn("source_version", compact)


if __name__ == "__main__":
    unittest.main()
