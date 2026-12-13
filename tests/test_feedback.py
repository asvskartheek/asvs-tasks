import json
import tempfile
import time
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from console.activity import activity
from console.feedback import feedback, inbox, media, submit, token


class Feedback(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.registry = self.root / "registry.json"
        self.thread = str(uuid.uuid4())
        self.asset = self.root / "preview.mp4"
        self.asset.write_bytes(b"sample")
        self.spec = {"thread": self.thread, "media": str(self.asset)}
        self.path = inbox(self.registry, self.spec)
        self.start = 100
        self.uid = str(uuid.uuid4())
        self.body = {
            "id": self.uid,
            "note": "Check sound\n\nCheck lighting",
            "at": 4.5,
            "token": token(self.spec, self.start, media(self.spec)),
        }
        runner = patch("console.feedback.subprocess.run")
        self.queue = runner.start()
        self.addCleanup(runner.stop)
        self.queue.return_value.returncode = 0

    def snapshot(self, start=100, notes=None):
        data = {
            "task": {"state": "Verified"},
            "session": {"notes": notes or []},
            "attempts": [{"start": start}],
        }
        feedback(self.registry, self.spec, data)
        return data

    def test_wrong_thread_stale_iteration_or_asset_cannot_send(self):
        other = dict(self.spec, thread=str(uuid.uuid4()))
        for spec, start in [(other, self.start), (self.spec, self.start + 1)]:
            with self.assertRaises(ValueError):
                submit(self.registry, spec, self.body, start)
        self.asset.write_bytes(b"different asset")
        with self.assertRaises(ValueError):
            submit(self.registry, self.spec, self.body, self.start)
        self.queue.assert_not_called()
        self.assertFalse(self.path.exists())
        self.assertFalse(inbox(self.registry, other).exists())

    def test_repeated_submission_and_chat_echo_are_deduplicated(self):
        for _ in range(2):
            self.assertEqual(
                submit(self.registry, self.spec, self.body, self.start), "Queued"
            )
        self.queue.assert_called_once()
        argv = self.queue.call_args.args[0]
        self.assertEqual(argv[argv.index("--thread") + 1], self.thread)
        message = argv[argv.index("--message") + 1]
        self.assertIn("4.50s", message)
        self.assertIn(media(self.spec)["hash"], message)
        data = self.snapshot(
            notes=[{"id": "echo", "time": time.time(), "text": message}]
        )
        self.assertEqual(len(data["inbox"]["notes"]), 1)
        self.assertEqual(data["task"]["openFindings"], 2)
        self.assertEqual(data["task"]["state"], "Feedback open")

    def test_failed_delivery_is_persisted_without_silent_resend(self):
        self.queue.side_effect = OSError("offline")
        for _ in range(2):
            status = submit(self.registry, self.spec, self.body, self.start)
            self.assertEqual(status, "Saved · delivery unconfirmed")
        self.queue.assert_called_once()
        self.assertEqual(self.snapshot()["inbox"]["notes"][0]["delivery"], status)

    @patch("console.feedback.duration", return_value=15)
    def test_batch_and_receipt(self, probe):
        self.body.update(
            note="",
            at=None,
            moments=[dict(at=0, text="First"), dict(at=14, text="Last")],
        )
        submit(self.registry, self.spec, self.body, self.start)
        self.queue.assert_called_once()
        message = self.queue.call_args.args[0][-2]
        self.assertIn("[0:14] Last", message)
        note = self.snapshot()["inbox"]["notes"][0]
        self.assertEqual(note["delivery"], "Queued")
        self.assertEqual(len(note["findings"]), 2)
        receipt = self.snapshot(notes=[dict(id="echo", time=time.time(), text=message)])
        self.assertEqual(receipt["inbox"]["notes"][0]["delivery"], "Received")

    @patch("console.feedback.duration", return_value=15)
    def test_invalid_moments(self, probe):
        for t in (-1, 15, 1.1, True):
            with self.assertRaises(ValueError):
                submit(
                    self.registry,
                    self.spec,
                    dict(self.body, at=None, moments=[dict(at=t, text="test")]),
                    self.start,
                )
        self.queue.assert_not_called()

    def test_each_finding_requires_current_independent_evidence(self):
        submit(self.registry, self.spec, self.body, self.start)
        proof = {
            "type": "verification",
            "id": self.uid + "-0",
            "iterationStart": self.start,
            "hash": media(self.spec)["hash"],
            "time": time.time() + 1,
            "passed": True,
            "method": "Agent",
            "evidence": "Checked sound against the source",
        }

        def log(**changes):
            with self.path.open("a") as f:
                f.write(json.dumps({**proof, **changes}) + "\n")

        log(time=self.start)
        log(hash="stale")
        log(iterationStart=99)
        log(id="other")
        log(evidence=" ")
        log(method="Unknown")
        self.assertEqual(self.snapshot()["task"]["openFindings"], 2)
        log()
        self.assertEqual(self.snapshot()["task"]["openFindings"], 1)
        log(id=self.uid + "-1", evidence="Checked lighting continuity")
        self.assertEqual(self.snapshot()["task"]["state"], "Verified")
        self.assertEqual(self.snapshot(self.start + 1)["task"]["openFindings"], 2)
        self.asset.write_bytes(b"another cut")
        self.assertEqual(self.snapshot()["task"]["openFindings"], 2)

    def test_activity_includes_only_linked_public_messages_and_current_turn(self):
        path = self.root / (self.thread + ".jsonl")
        spec = dict(self.spec, chat=str(path), since=100)

        def event(t, kind, **fields):
            return (
                json.dumps(
                    {
                        "type": "event_msg",
                        "timestamp": datetime.fromtimestamp(
                            t, timezone.utc
                        ).isoformat(),
                        "payload": {"type": kind, **fields},
                    }
                )
                + "\n"
            )

        def message(t, kind, phase, thread=self.thread):
            return event(
                t,
                "item_completed",
                thread_id=thread,
                turn_id="new",
                item={
                    "type": kind,
                    "phase": phase,
                    "id": str(t),
                    "content": [{"type": "Text", "text": "sample"}],
                },
            )

        path.write_text(
            message(90, "UserMessage", None)
            + event(101, "task_started", turn_id="new")
            + message(102, "UserMessage", None, thread="other")
            + message(103, "AgentMessage", "analysis")
            + message(104, "UserMessage", None)
            + message(105, "AgentMessage", "commentary")
            + event(106, "task_complete", turn_id="old")
        )
        for _ in range(2):
            result = activity(spec)
            self.assertTrue(result["active"])
            self.assertEqual([m["time"] for m in result["notes"]], [104])
            self.assertEqual([m["time"] for m in result["updates"]], [105])
        with path.open("a") as f:
            f.write(event(107, "task_complete", turn_id="new"))
        self.assertFalse(activity(spec)["active"])
        with self.assertRaises(ValueError):
            activity(dict(spec, thread=str(uuid.uuid4())))
