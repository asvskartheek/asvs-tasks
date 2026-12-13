import unittest
from graphlib import CycleError

from console.graph import node, resolve


class TaskGraph(unittest.TestCase):
    def test_fork_join_and_nested_failure(self):
        review = node(
            "review",
            "Review",
            ["create"],
            children=[
                node("listen", "Listen", status="passed"),
                node("picture", "Visual", status="failed"),
                node("owner", "Owner", ["listen", "picture"]),
            ],
        )
        publish = node("post", "Publish", ["review"])
        resolve([publish, review, node("create", "Create", status="passed")])
        self.assertEqual(review["status"], "failed")
        self.assertEqual(review["children"][-1]["waitingOn"], ["picture"])
        self.assertEqual(publish["waitingOn"], ["review"])
        self.assertEqual(publish["rank"], 2)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            resolve([node("a", "A", ["absent"])])
        with self.assertRaises(CycleError):
            resolve([node("a", "A", ["b"]), node("b", "B", ["a"])])

    def test_failed_verification_blocks_descendants_even_with_old_success(self):
        child = node("check", "Check", status="check_failed")
        create = node("create", "Create", children=[child])
        review = node("review", "Review", ["create"], status="passed")
        publish = node("post", "Post", ["review"])
        resolve([create, review, publish])
        self.assertEqual(create["status"], "failed")
        self.assertEqual(review["status"], "waiting")
        self.assertEqual(publish["waitingOn"], ["review"])

    def test_review_evidence_and_owner_join(self):
        from console.graph import review_graph

        plan = [
            {"step": "render", "needs": []},
            {"step": "visual-review", "needs": ["render"]},
        ]
        stages = [
            {
                "name": p["step"],
                "status": "passed",
                "start": i,
                "end": i + 1,
                "observations": [{"id": str(i)}],
            }
            for i, p in enumerate(plan)
        ]
        job = {
            "log": [
                {
                    "stage": "Revise reel",
                    "status": "passed",
                    "time": 5,
                    "detail": "ready",
                }
            ],
            "comparison": {"results": {"B": {"meets": True}}},
            "usage": [{"step": "checkpoint", "start": 4, "name": "MP4"}],
        }
        data = {
            "attempts": [{"start": 0, "stages": stages}],
            "revisions": [job],
            "delivery": {},
            "cycles": [],
            "rows": [],
        }
        cut = {"decision": None, "manifest": {"sha256": "abc"}}
        _create, review, publish, _improve = review_graph(data, cut, plan)
        visual, _comparison, kit, owner = review["children"]
        self.assertEqual(visual["checks"], [{"id": "1"}])
        self.assertEqual(kit["checks"][0]["name"], "MP4")
        self.assertEqual(kit["needs"], ["comparison"])
        self.assertEqual(owner["start"], 5)
        self.assertEqual(owner["status"], "waiting")
        self.assertEqual(publish["waitingOn"], ["review"])
        cut["decision"] = {"action": "approve", "time": 11}
        data["delivery"]["Example"] = {"status": "published"}
        _, review, publish, _ = review_graph(data, cut, plan)
        self.assertEqual(review["status"], "passed")
        self.assertFalse(publish["waitingOn"])
        self.assertNotEqual(publish["status"], "passed")
        data["delivery"]["Example"].update(
            status="verified", url="https://example.org/"
        )
        self.assertEqual(review_graph(data, cut, plan)[2]["status"], "passed")

    def test_analysis_request_stops_before_worker_or_model(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from console import revise

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict("os.environ"),
            patch.object(revise, "plan") as plan,
            patch.object(revise, "rewrite") as rewrite,
        ):
            job = Path(tmp)
            (job / "source.json").write_text(
                json.dumps(
                    {
                        "note": "Dont iterate immediate. Do some deep error analysis before trying another iteration."
                    }
                )
            )
            revise.main(job.parent, job)
            plan.assert_not_called()
            rewrite.assert_not_called()
            self.assertEqual(
                json.loads((job / "work.jsonl").read_text())["status"], "paused"
            )
            self.assertFalse(revise.analysis_first("Rework the opening"))
