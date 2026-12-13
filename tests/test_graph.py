import unittest
from graphlib import CycleError
from console.graph import resolve, node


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
