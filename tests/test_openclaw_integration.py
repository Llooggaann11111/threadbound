from __future__ import annotations

import unittest

from threadbound_app.integrations.openclaw_bridge import OpenClawBridge


class OpenClawIntegrationTest(unittest.TestCase):
    def test_vendored_openclaw_metadata_is_available(self) -> None:
        bridge = OpenClawBridge()
        status = bridge.status()

        self.assertTrue(status["exists"])
        self.assertEqual(status["metadata"]["name"], "openclaw")
        self.assertEqual(status["metadata"]["license"], "MIT")
        self.assertGreater(status["file_count"], 1000)
        self.assertIn("extensions", status["inventory"])


if __name__ == "__main__":
    unittest.main()
