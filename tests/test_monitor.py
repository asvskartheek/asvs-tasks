import json
import tempfile
import unittest
from pathlib import Path

from console.monitor import portfolio
from console.server import task_summary
from console.track import record


class Monitor(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.plan = {
            "title": "Demo",
            "steps": [
                {"step": "A", "needs": [], "seconds": 20},
                {"step": "B", "needs": [], "seconds": 10},
                {"step": "Join", "needs": ["A", "B"], "seconds": 5},
            ],
        }
        record(self.root, "start", plan=self.plan)

    def test_fork_join(self):
        for k in "AB":
            record(self.root, "running", k)
        summary, _ = task_summary(self.root)
        self.assertAlmostEqual(summary["remaining"], 25, delta=1)
        with self.assertRaises(ValueError):
            record(self.root, "running", "Join")
        for k in ("A", "B", "Join"):
            if k == "Join":
                record(self.root, "running", k)
            record(self.root, "verifying", k)
            with self.assertRaises(ValueError):
                record(self.root, "passed", k)
            record(self.root, "passed", k, k + " evidence")
        summary, _ = task_summary(self.root)
        self.assertEqual(
            [s["evidence"] for s in summary["graph"]],
            ["A evidence", "B evidence", "Join evidence"],
        )
        self.assertEqual(summary["attempts"][0]["checks"], 3)
        self.assertEqual(summary["status"], "passed")
        self.assertEqual(summary["graph"][2]["waitingOn"], [])

    def test_feed_isolation(self):
        file = self.root / "registry.json"
        file.write_text(
            json.dumps(
                {
                    "ok": {"path": str(self.root)},
                    "missing": {"path": str(self.root / "missing")},
                }
            )
        )
        board = portfolio(file, "ok", task_summary)
        self.assertEqual(board["cards"][1]["state"], "Feed unavailable")
        self.assertEqual(board["detail"]["title"], "Demo")
        self.assertIsNone(portfolio(file, "missing", task_summary)["detail"])
        with self.assertRaises(KeyError):
            portfolio(file, "../ok", task_summary)

    def test_reject_cycle(self):
        self.plan["steps"][0]["needs"] = ["Join"]
        with self.assertRaises(ValueError):
            record(self.root / "cycle", "start", plan=self.plan)
