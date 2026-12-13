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

    def test_missing_frame_skips_both_reviewers(self):
        import visual_review

        with (
            patch("visual_review.samples", return_value=[(0, "frame")]),
            patch("visual_review.fingerprint", return_value="same"),
            patch("observations.screen") as local,
            patch("visual_review.judge") as judge,
        ):
            with self.assertRaisesRegex(SystemExit, "LOOPBACK.*Code"):
                visual_review.review_cut(dict(length=120))
            local.assert_not_called()
            judge.assert_not_called()

    def test_feedback_becomes_cheap_checks(self):
        from lessons import owner_feedback, prior_checks, records, enforce
        from observations import cascade
        from unittest.mock import Mock

        rejected = {"scenes": [{"line": "Where is the bead?"}]}
        with patch.dict(os.environ, ASVS_LESSONS=str(self.root / "lessons.jsonl")):
            decision = dict(
                action="revise", note="Boring hook and no music mix", sha256="abc"
            )
            for _ in range(2):
                owner_feedback(rejected, decision)
            self.assertCountEqual(
                [r["kind"] for r in records()],
                ["probe", "probe", "mix", "opening", "cut"],
            )
            for check in [
                lambda: prior_checks({"scenes": [{"line": "WHERE is the bead!"}]}),
                lambda: enforce("cut", "abc"),
                lambda: enforce("mix", "missing"),
            ]:
                d1, agent = Mock(), Mock()
                with self.assertRaisesRegex(SystemExit, "LOOPBACK.*Code"):
                    cascade(check, d1, agent)
                d1.assert_not_called()
                agent.assert_not_called()
            prior_checks({"scenes": [{"line": "One bead is missing."}]})
            enforce("mix", "measured")

    def test_agent_rejection_generalizes_to_other_counts(self):
        from weights_checks import sale_check, pair_check

        pair_check(dict(pairs=[[4, 2], [4, 2]]))
        for pairs in [[[2, 1], [4, 2]], [[3, 1], [3, 1]]]:
            with self.assertRaises(SystemExit):
                pair_check(dict(pairs=pairs))
        sale = dict(rows=2, per_row=3, missing=1, opening=6, weights=[4, 2, 1])
        sale_check(dict(sale=sale))
        with self.assertRaises(SystemExit):
            sale_check(dict(sale=dict(sale, opening=7)))

    def test_pre_render_layout_rejects_previous_band(self):
        from weights_checks import check_layout

        with self.assertRaisesRegex(SystemExit, "LOOPBACK.*Code"):
            check_layout(dict(y=[175, 1050], font=50, width=692))
        with self.assertRaisesRegex(SystemExit, "90px"):
            check_layout(dict(y=[1056] * 20, font=62, width=720, tray_y=966))
        check_layout(dict(y=[1056] * 20, font=64, width=720, tray_y=870))

    def test_revision_inherits_feedback_and_replays_without_models(self):
        from console.revise import learn, save
        from console.calibrate import replay
        from lessons import records

        with patch.dict(os.environ):
            job = self.root / "revision"
            job.mkdir()
            save(self.root / "story.json", {"scenes": [{"line": "First line."}]})
            save(
                job / "source.json",
                dict(action="revise", sha256="old", note="Bad hook"),
            )
            save(
                job / "brief.json",
                dict(probe="Is the question specific to one object?"),
            )
            learn(self.root, job)
            previous = records()
            self.assertIn(
                "Is the question specific to one object?",
                [r.get("question") for r in previous],
            )
            parent = job / "task" / "runs" / "second"
            future = parent / "revision"
            future.mkdir(parents=True)
            save(parent / "story.json", {"scenes": [{"line": "Second."}]})
            save(
                future / "source.json",
                dict(action="revise", sha256="new", note="Needs music"),
            )
            learn(parent, future)
            self.assertTrue(all(r in records() for r in previous))
            with patch("observations.screen") as d1, patch("provider.agent") as agent:
                replay(future)
                self.assertEqual(
                    len(json.loads((future / "controls.json").read_text())), 4
                )
                d1.assert_not_called()
                agent.assert_not_called()

    def test_unchanged_failed_shot_blocks_even_if_other_frames_change(self):
        import visual_review

        with patch.dict(os.environ, ASVS_LESSONS=str(self.root / "lessons.jsonl")):
            visual_review.remember_findings(
                [(0, "first"), (67, "bad")],
                {"composition": {"fix": "Enlarge the caption and active weight."}},
                dict(
                    finding="Composition",
                    scores=[dict(name="Composition", at=67.0, status="failed")],
                ),
            )
            with (
                patch(
                    "visual_review.samples", return_value=[(0, "changed"), (67, "bad")]
                ),
                patch("visual_review.fingerprint", return_value="new"),
                patch("observations.screen") as d1,
                patch("visual_review.judge") as agent,
            ):
                with self.assertRaisesRegex(SystemExit, "LOOPBACK.*Code.*Enlarge"):
                    visual_review.review_cut(dict(length=120))
                d1.assert_not_called()
                agent.assert_not_called()

    def test_coverage_uses_recorded_lengths_and_excludes_closeups(self):
        import io, wave, zipfile
        from weights_checks import check_coverage
        from weights import STORY

        speech = self.root / "speech.zip"
        with zipfile.ZipFile(speech, "w") as out:
            for i in range(20):
                buf = io.BytesIO()
                with wave.open(buf, "wb") as w:
                    w.setparams((1, 2, 100, 0, "NONE", ""))
                    w.writeframes(bytes(1000))
                out.writestr(f"{i:03d}.wav", buf.getvalue())
        with self.assertRaisesRegex(SystemExit, "LOOPBACK.*Code"):
            check_coverage(STORY, dict(macro=[]), speech)
        self.assertLess(
            check_coverage(STORY, dict(macro=[1, 9, 11, 14, 15]), speech), 48
        )

    def test_stone_trajectory_bounds(self):
        from weights_checks import check_layout

        base = dict(y=[1056] * 20, font=68, width=720, tray_y=257)
        with self.assertRaisesRegex(SystemExit, "LOOPBACK.*Code.*moving stone"):
            check_layout(dict(base, center=522, radius=324, lift=690))
        check_layout(dict(base, center=553, radius=282, lift=169))

    def test_storyboard_study_cannot_approve_or_proceed_with_stale_inputs(self):
        from console import study
        from unittest.mock import Mock
        from hashlib import sha256
        from weights import STORY

        run = self.root / "task" / "runs" / "sample"
        run.mkdir(parents=True)
        (run / "story.json").write_text(json.dumps(STORY))
        (run / "speech.zip").write_bytes(b"voice")
        state = {
            step: dict(sha256=sha256((run / file).read_bytes()).hexdigest())
            for step, file in (("script", "story.json"), ("voice", "speech.zip"))
        }
        (run / "state.json").write_text(json.dumps(state))
        produce = Mock(side_effect=lambda samples: {key: b"frame" for key in samples})
        scores = {
            k: dict(score=3, at=0, evidence="Detailed review evidence")
            for k in study.FLOORS
        }
        with (
            patch.dict(os.environ),
            patch.object(study, "screen") as local,
            patch.object(study, "judge", return_value=scores) as judge,
        ):
            study.preview(run, produce)
            local.assert_called_once()
            judge.assert_called_once()
            self.assertFalse((run / "decisions.jsonl").exists())
            self.assertFalse((run / "visual.json").exists())
            self.assertTrue(lines(self.root / "previews.jsonl")[-1]["ready"])
            (run / "speech.zip").write_bytes(b"edited")
            with self.assertRaisesRegex(SystemExit, "LOOPBACK.*Code"):
                study.preview(run, produce)
            produce.assert_called_once()
            local.assert_called_once()
            judge.assert_called_once()
            self.assertFalse(lines(self.root / "previews.jsonl")[-1]["ready"])

    def test_spoiler_is_a_code_failure_before_models(self):
        import copy
        from observations import cascade
        from lessons import prior_checks
        from weights import STORY
        from unittest.mock import Mock

        prior_checks(STORY)
        for line in ("Set the two aside.", "Take four plus one.", "Leave out the 2."):
            script = copy.deepcopy(STORY)
            script["scenes"][10]["line"] = line
            d1, agent = Mock(), Mock()
            with self.assertRaisesRegex(SystemExit, "LOOPBACK.*Code.*solution"):
                cascade(lambda: prior_checks(script), d1, agent)
            d1.assert_not_called()
            agent.assert_not_called()

    def test_answer_timing(self):
        from weights_checks import purchase_timing, check_reveal

        check_reveal(purchase_timing())
        for moves in ((11.04, 12.70, 12.95), (11, 13, 13.7)):
            with self.assertRaisesRegex(SystemExit, "LOOPBACK.*Code"):
                check_reveal(dict(answer=13, moves=moves))

    def test_unrelated_film_cannot_inherit_authored_checks(self):
        from copy import deepcopy
        from contracts import for_story
        from lessons import prior_checks
        from weights import STORY

        self.assertIsNotNone(for_story(STORY))
        other = deepcopy(STORY)
        other["topic"] = "How shadows work"
        other["pairs"] = [[1, 3], [99, 4]]
        other["sale"] = {"weights": [8, 4, 1]}
        other["scenes"][10]["line"] = "Set the two aside."
        self.assertIsNone(for_story(other))
        with patch("weights_checks.preflight") as custom:
            prior_checks(other)
            custom.assert_not_called()
        other = deepcopy(STORY)
        other["scenes"][0]["art"] = []
        self.assertIsNone(for_story(other))
