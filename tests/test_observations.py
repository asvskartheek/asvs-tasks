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

    def test_one_inference_for_all_questions_and_saved_thresholds(self):
        from observations import QUESTIONS, evaluate_batch
        from unittest.mock import Mock

        answers = {k: {"probability": 0.1} for k in QUESTIONS}
        answers["subscribe"]["probability"] = 0.95
        predict = Mock(return_value={"answers": answers})
        with patch.dict(
            os.environ,
            ASVS_CHECK_LOG=str(self.log),
            ASVS_D1_THRESHOLDS='{"curiosity":0.5}',
        ):
            flags = evaluate_batch(predict, None, None, self.root, "sample")
        self.assertEqual(predict.call_count, 1)
        self.assertEqual(len(flags), 2)
        result = lines(self.log)[-1]
        self.assertEqual(result["status"], "flagged")
        self.assertEqual(len(result["questions"]), len(QUESTIONS))
        self.assertEqual(
            next(q for q in result["questions"] if q["key"] == "curiosity")[
                "threshold"
            ],
            0.5,
        )

    def test_code_failure_skips_d1_and_agent(self):
        import contextlib, runpy, story_check
        from weights import STORY

        request = {key: STORY[key] for key in ("topic", "format", "length")}
        (self.root / "input.json").write_text(json.dumps(request))
        (self.root / "story.json").write_text(json.dumps(STORY))
        with (
            contextlib.chdir(self.root),
            patch("provider.profile", return_value={}),
            patch("observations.screen") as batch,
            patch("provider.agent") as agent,
        ):
            with self.assertRaisesRegex(SystemExit, "pronunciation"):
                runpy.run_path(story_check.__file__, run_name="__main__")
            agent.assert_not_called()
            batch.assert_not_called()

    def test_d1_failure_skips_agent(self):
        import contextlib, runpy, story_check
        from weights import STORY

        request = {key: STORY[key] for key in ("topic", "format", "length")}
        (self.root / "input.json").write_text(json.dumps(request))
        (self.root / "story.json").write_text(json.dumps(STORY))
        cfg = {
            "pronunciations": {
                name: dict(approved=True, say=name, source="https://example.org")
                for name in STORY["names"]
            }
        }
        with (
            contextlib.chdir(self.root),
            patch("provider.profile", return_value=cfg),
            patch(
                "observations.screen", side_effect=SystemExit("D1 requested revision")
            ) as batch,
            patch("provider.agent") as agent,
        ):
            with self.assertRaisesRegex(SystemExit, "D1"):
                runpy.run_path(story_check.__file__, run_name="__main__")
            batch.assert_called_once()
            agent.assert_not_called()
