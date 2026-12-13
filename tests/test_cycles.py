import json
from pathlib import Path
import tempfile
import unittest
from console.cycles import overview, require_analysis


class Analysis(unittest.TestCase):
    def test_across_revisions_before_next_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            history = [
                dict(
                    iteration=i + 1,
                    revision=i // 6,
                    start=i,
                    end=i + 1,
                    status="Reworked",
                    stages=[
                        dict(
                            name="visual-review",
                            start=i,
                            end=i + 1,
                            status="failed",
                            reason="composition 2/4 at 67s",
                            observations=[],
                        )
                    ],
                )
                for i in range(20)
            ]
            require_analysis(overview(root, history[:9]))
            first = overview(root, history[:10])
            self.assertEqual(first[0]["causes"], [("composition", 10)])
            self.assertIsNone(first[0]["usd"])
            with self.assertRaisesRegex(ValueError, "1–10"):
                require_analysis(first)
            path = root / "analysis.jsonl"
            row = dict(
                id=first[0]["id"], diagnosis="clipped", change="uncrop", test="edges"
            )
            path.write_text(json.dumps(row) + "\n")
            require_analysis(overview(root, history[:19]))
            with self.assertRaisesRegex(ValueError, "11–20"):
                require_analysis(overview(root, history))
            history[0]["stages"][0]["reason"] = "different failure"
            with self.assertRaisesRegex(ValueError, "1–10"):
                require_analysis(overview(root, history))

    def test_flat_ratings_stop_before_ten(self):
        with tempfile.TemporaryDirectory() as folder:
            score = dict(name="Composition", score=2, minimum=3, status="failed")
            stage = dict(
                name="visual-review",
                start=0,
                end=1,
                status="failed",
                observations=[dict(method="Agent", scores=[score])],
            )
            attempts = [
                dict(
                    iteration=n + 1,
                    start=n,
                    end=n + 1,
                    status="Reworked",
                    stages=[stage],
                )
                for n in range(3)
            ]
            root = Path(folder)
            self.assertEqual(overview(root, attempts[:2]), [])
            with self.assertRaisesRegex(ValueError, "1–3"):
                require_analysis(overview(root, attempts))
            attempts[-1]["stages"] = []
            self.assertFalse(overview(root, attempts))
