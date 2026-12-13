import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "create-video"))
from observations import account, observe
from console.server import attach_checks, lines


class Observations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.log = self.root / "checks.jsonl"

    def test_measurement_and_interruption(self):
        with patch.dict(os.environ, ASVS_CHECK_LOG=str(self.log)):
            with self.assertRaises(SystemExit):
                with observe("Threshold"):
                    raise SystemExit("private text")
        start, end = lines(self.log)
        self.assertEqual(end["status"], "failed")
        self.assertGreaterEqual(end["cpu"], 0)
        self.assertGreater(end["peak_mb"], 0)
        self.assertNotIn("private text", self.log.read_text())
        stage = dict(start=start["start"] - 1, end=start["start"] + 1)
        attempts = [dict(start=stage["start"], stages=[stage])]
        attach_checks([self.root], attempts)
        self.assertEqual(stage.pop("observations"), [end])
        self.log.write_text(json.dumps(start) + "\n")
        attach_checks([self.root], attempts)
        self.assertEqual(stage["observations"][0]["status"], "interrupted")

    def test_provider_fields_only(self):
        row = {}
        account(
            row,
            dict(
                modelUsage={"example": {}},
                usage=dict(
                    input_tokens=12, output_tokens=3, cache_read_input_tokens=34
                ),
                total_cost_usd=0.012,
                result="private",
            ),
        )
        self.assertEqual(
            row,
            dict(
                models=["example"],
                input_tokens=12,
                output_tokens=3,
                cache_read_input_tokens=34,
                usd=0.012,
            ),
        )
        empty = {}
        account(empty, {"result": "data"})
        self.assertEqual(empty, {})

    def test_replay_requires_same_iteration_and_hashes(self):
        hashes = dict(script="a", voice="b", render="c")
        run = dict(
            start=10,
            stages=[dict(name=k, status="passed", sha256=v) for k, v in hashes.items()],
        )
        record = dict(start=10, hashes=hashes, checks=[dict(name="Intro")])
        for timestamp, digest, expected in [
            (11, "c", False),
            (10, "x", False),
            (10, "c", True),
        ]:
            record["start"] = timestamp
            record["hashes"]["render"] = digest
            (self.root / "local.json").write_text(json.dumps(record))
            attach_checks([self.root], [run])
            self.assertEqual("replay" in run, expected)
