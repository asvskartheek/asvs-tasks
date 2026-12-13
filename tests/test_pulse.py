import json
import tempfile
import time
import unittest
from pathlib import Path

from console.pulse import Tracker


class PulseTests(unittest.TestCase):
    def test_idle_refresh_and_transition_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = ["Creating"]

            def collect():
                return [{"id": "a", "state": state[0]}], {"a": {"title": "A"}}

            journal = Path(tmp) / "changes.jsonl"
            watcher = Tracker(collect, journal)
            watcher.start()
            try:
                state[0] = "Verified"
                # No HTTP requests are needed to detect the change.
                time.sleep(2.25)
                board = watcher.board("a")
                self.assertGreaterEqual(board["pulse"]["scans"], 3)
                self.assertEqual(board["cards"][0]["state"], "Verified")
                self.assertEqual(
                    [
                        json.loads(line)["tasks"]["a"]["state"]
                        for line in journal.read_text().splitlines()
                    ],
                    ["Creating", "Verified"],
                )
                self.assertEqual(board["pulse"]["changes"], 2)
                self.assertNotIn("title", journal.read_text())
            finally:
                watcher.close()
            self.assertFalse(watcher.thread.is_alive())

    def test_error_keeps_snapshot_but_marks_stale_until_recovery(self):
        def outage():
            raise ValueError("private path")

        def normal():
            return [{"id": "a", "state": "Creating"}], {"a": {}}

        tracker = Tracker(normal)
        tracker.scan()
        tracker.collect = outage
        tracker.scan()
        self.assertFalse(tracker.board("a")["pulse"]["healthy"])
        self.assertNotIn("private path", str(tracker.board("a")))
        tracker.collect = normal
        tracker.scan()
        self.assertTrue(tracker.board("a")["pulse"]["healthy"])
        self.assertEqual(tracker.board("a")["pulse"]["errors"], 1)
        with self.assertRaises(KeyError):
            tracker.board("invalid")
