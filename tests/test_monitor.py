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
        self.plan.update(
            task="Example",
            checks=[
                dict(
                    step=s["step"],
                    id=s["step"],
                    question="All required artifacts?",
                    metric="Missing files",
                    op="max",
                    value=0,
                )
                for s in self.plan["steps"]
            ],
        )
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
            record(self.root, "passed", k, k + " evidence", measurements={k: 0})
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

    def test_retry_requires_new_rule_for_failed_step(self):
        record(self.root, "running", "A")
        record(self.root, "verifying", "A")
        with self.assertRaises(ValueError):
            record(self.root, "passed", "A", "trust me")
        self.assertEqual(
            record(self.root, "passed", "A", "missing image", measurements={"A": 1}),
            "failed",
        )
        self.plan["reason"] = "Missing image escaped file check"
        with self.assertRaises(ValueError):
            record(self.root, "start", plan=self.plan)
        self.plan["local"] = [
            dict(
                step="B",
                id="images",
                question="Image present?",
                metric="Images",
                op="min",
                value=1,
            )
        ]
        with self.assertRaises(ValueError):
            record(self.root, "start", plan=self.plan)
        self.plan["local"][0]["step"] = "A"
        record(self.root, "start", plan=self.plan)
        first, second = task_summary(self.root)[0]["policies"]
        self.assertEqual(first["policy"]["version"], second["policy"]["version"])
        self.assertEqual(first["policy"]["instance"], second["policy"]["instance"])
        self.assertEqual(second["changes"][0]["scope"], "Instance")
        self.assertEqual(first["results"], {"A": 1})
        other = self.root / "other"
        self.plan.pop("local")
        record(other, "start", plan=self.plan)
        other_policy = task_summary(other)[0]["policies"][0]["policy"]
        self.assertEqual(other_policy["version"], first["policy"]["version"])
        self.assertNotEqual(other_policy["instance"], first["policy"]["instance"])
        self.assertFalse(other_policy["local"])

    def test_coalesced_snapshots_keep_task_identity(self):
        import gzip
        from console.server import ConsoleServer, Handler
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import Mock, patch

        with ConsoleServer(("127.0.0.1", 0), Handler) as server:
            loader = Mock(return_value={"id": "one"})
            with patch("console.server.time.monotonic", return_value=100) as now:
                with ThreadPoolExecutor(max_workers=8) as pool:
                    copies = list(
                        pool.map(
                            lambda _: server.snapshot_bytes("one", loader), range(16)
                        )
                    )
                loader.assert_called_once()
                self.assertTrue(
                    all(
                        json.loads(gzip.decompress(pair[1]))["id"] == "one"
                        for pair in copies
                    )
                )
                second = server.snapshot_bytes("two", lambda: {"id": "two"})
                self.assertEqual(json.loads(second[0])["id"], "two")
                now.return_value = 101
                server.snapshot_bytes("one", loader)
                self.assertEqual(loader.call_count, 2)
