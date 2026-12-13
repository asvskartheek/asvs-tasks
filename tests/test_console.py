import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from console.server import decide, digest, messages, snapshot


class ReviewTest(unittest.TestCase):
    def write(self, name, value):
        (self.root / name).write_text(json.dumps(value))

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        state = {}
        events = []
        plan = []
        for name, file in [
            ("script", "story.json"),
            ("voice", "speech.zip"),
            ("render", "final.mp4"),
            ("visual-review", "visual.json"),
        ]:
            self.write(
                file,
                {"video": state["render"]["sha256"], "criteria": {}}
                if name == "visual-review"
                else name,
            )
            state[name] = {"sha256": digest(self.root / file)}
            plan.append(dict(step=name, seconds=4, basis="initial"))
            events.append(dict(step=name, time=2, status="passed", **state[name]))
        self.write("state.json", state)
        self.write("cover.jpg", "cover")
        self.manifest = dict(
            sha256=state["render"]["sha256"],
            cover=digest(self.root / "cover.jpg"),
            platforms={
                "a": dict(account="test", visibility="public", caption="text"),
                "b": {},
            },
        )
        self.write("destinations.json", self.manifest)
        self.events = [
            dict(
                status="started",
                time=1,
                request={"length": 120},
                forecast={"steps": plan},
            ),
            *events,
            dict(status="passed", time=3),
        ]
        self.save()
        self.action = dict(
            action="approve",
            version=snapshot(self.root)[1]["version"],
            revision=0,
            targets=["a"],
        )

    def save(self):
        (self.root / "live.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in self.events)
        )

    def test_scope_and_replay(self):
        with self.assertRaises(ValueError):
            decide(self.root, dict(self.action, targets=[]))
        with self.assertRaises(KeyError):
            decide(self.root, dict(self.action, targets=["unknown"]))
        before = set(self.root.iterdir())
        decide(self.root, self.action)
        self.assertEqual(
            set(self.root.iterdir()) - before, {self.root / "decisions.jsonl"}
        )
        self.assertEqual(list(snapshot(self.root)[1]["decision"]["targets"]), ["a"])
        with self.assertRaises(ValueError):
            decide(self.root, self.action)

    def test_delivery_requires_current_approval_and_link(self):
        from console.delivery import record
        from console.server import task_summary

        name = "YouTube Shorts"
        self.manifest["platforms"][name] = self.manifest["platforms"].pop("a")
        self.write("destinations.json", self.manifest)
        version = snapshot(self.root)[1]["version"]
        link = "https://www.youtube.com/shorts/abcdefghijk"
        with self.assertRaises(ValueError):
            record(self.root, name, "sharing", version)
        decide(self.root, dict(self.action, version=version, targets=[name]))
        for platform, step, v in [
            (name, "published", version),
            ("Instagram Reels", "sharing", version),
            (name, "sharing", "old"),
        ]:
            with self.assertRaises(ValueError):
                record(self.root, platform, step, v)
        record(self.root, name, "sharing", version)
        with self.assertRaises(ValueError):
            record(self.root, name, "sharing", version)
        with self.assertRaises(ValueError):
            record(self.root, name, "published", version, "https://example.com/")
        record(self.root, name, "published", version, link)
        self.assertEqual(task_summary(self.root)[0]["task"]["state"], "Verifying links")
        with self.assertRaises(ValueError):
            record(self.root, name, "verified", version, link[:-1] + "z")
        record(self.root, name, "verified", version, link)
        self.assertEqual(task_summary(self.root)[0]["task"]["state"], "Published")
        self.write("final.mp4", "changed")
        self.assertFalse(task_summary(self.root)[0]["delivery"])

    def test_visual_verdict_belongs_to_the_review(self):
        from console.server import reconcile

        agent = dict(
            id="call",
            method="Agent",
            name="Visual assessment",
            status="completed",
            seconds=11.17,
        )
        rule = dict(
            id="rule",
            method="Code",
            name="Composition",
            status="failed",
            score=2,
            minimum=3,
            seconds=0.00001,
        )
        stage = dict(name="visual-review", status="failed", observations=[agent, rule])
        attempt = dict(stages=[stage])
        reconcile([attempt])
        self.assertEqual(attempt["failure"]["method"], "Agent")
        self.assertEqual(stage["observations"], [agent])
        self.assertEqual(agent["scores"], [rule])
        self.assertEqual(agent["status"], "failed")
        self.assertEqual(agent["call_status"], "completed")
        self.assertEqual(agent["seconds"], 11.17)

    def test_stale(self):
        decide(self.root, self.action)
        for field in ("account", "visibility", "caption"):
            self.manifest["platforms"]["a"][field] = "different"
            self.write("destinations.json", self.manifest)
            self.assertIsNone(snapshot(self.root)[1]["decision"])
            with self.assertRaises(ValueError):
                decide(self.root, dict(self.action, revision=1))
        self.write("final.mp4", "edited")
        self.assertIsNone(snapshot(self.root)[1])

    def test_blocked_control(self):
        self.events[-1]["status"] = "blocked"
        self.events[-2].update(status="failed", reason="composition")
        self.save()
        self.assertIsNone(snapshot(self.root)[1])
        self.assertIn("composition", json.dumps(messages(self.root)))
        with self.assertRaises(ValueError):
            decide(self.root, self.action)

    def test_notes(self):
        with self.assertRaises(ValueError):
            decide(self.root, dict(self.action, action="revise"))
        note = decide(
            self.root, dict(self.action, action="revise", at=22.5, note="Check cut")
        )
        self.assertEqual(note["at"], 22.5)
        self.assertFalse(note["targets"])
        decide(self.root, dict(self.action, action="reject", revision=1))
        self.assertEqual(snapshot(self.root)[1]["decision"]["action"], "reject")

    def test_http_boundary(self):
        import http.client
        import threading
        from http.server import ThreadingHTTPServer
        from console.server import Handler

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.root = self.root
        server.host = "127.0.0.1:%d" % server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(method, path, body=None, **headers):
            connection = http.client.HTTPConnection(server.host, timeout=3)
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            payload = response.read()
            connection.close()
            return response.status, payload

        video = "/video/" + self.action["version"]
        status, content = request("GET", video, Range="bytes=0-2")
        self.assertEqual(
            (status, content), (206, (self.root / "final.mp4").read_bytes()[:3])
        )
        self.assertEqual(request("GET", "/speech.zip")[0], 404)
        self.assertEqual(request("GET", "/messages", Host="example.org")[0], 403)
        body = json.dumps(self.action)
        headers = {"Content-Type": "application/json", "Origin": "https://example.org"}
        self.assertEqual(request("POST", "/decision", body, **headers)[0], 403)
        headers["Origin"] = "http://" + server.host
        self.assertEqual(request("POST", "/publish", body, **headers)[0], 403)
        self.assertFalse((self.root / "decisions.jsonl").exists())
        self.assertEqual(request("POST", "/decision", body, **headers)[0], 200)
        self.assertEqual(request("POST", "/decision", body, **headers)[0], 409)
        self.write("cover.jpg", "changed")
        self.assertEqual(request("GET", video)[0], 404)

    def test_verified_times_and_reuse(self):
        from console.server import measure

        events = [self.events[0]]
        for t, status in enumerate(
            [
                "running",
                "verifying",
                "failed",
                "running",
                "verifying",
                "passed",
                "running",
                "reused",
                "running",
                "check_failed",
                "running",
                "timeout",
                "running",
                "verifying",
            ],
            2,
        ):
            events.append(
                dict(
                    time=t,
                    status=status,
                    step="script",
                    sha256="abc",
                    reason="Revise story: retry" if status == "failed" else None,
                )
            )
        runs = snapshot(self.root, events)[0]["attempts"]
        runs[0]["iteration"] = 1
        measure(runs)
        failed, passed, hit, recheck, timeout, pending = runs[0]["stages"]
        self.assertEqual(runs[0]["checks"], 3)
        self.assertEqual(
            (failed["agent"], failed["work"], failed["verify"]), ("Story review", 1, 1)
        )
        self.assertEqual(passed["check"], 2)
        self.assertEqual(hit["source"], 1)
        self.assertEqual(recheck["verify"], 1)
        self.assertNotIn("work", recheck)
        for stage in (hit, timeout, pending):
            self.assertNotIn("check", stage)

    def test_history_and_interrupted_line(self):
        self.events = self.events[:1] + [
            dict(step="script", time=3, status="running", attempt=1),
            dict(step="script", time=4, status="failed", attempt=1, reason="revise"),
            dict(step="script", time=5, status="running", attempt=2),
            dict(step="script", time=6, status="verifying", attempt=2),
        ]
        self.save()
        with (self.root / "live.jsonl").open("a") as log:
            log.write('{"step":')
        summary, review = snapshot(self.root)
        self.assertIsNone(review)
        self.assertEqual(summary["rows"][0]["attempt"], 2)
        self.assertEqual(summary["rows"][0]["failures"], ["revise"])
        self.assertEqual(summary["rows"][1]["status"], "queued")

    def test_prepare_binds_kit(self):
        import zipfile
        from console.prepare import prepare

        directory = self.root / "kit"
        directory.mkdir()
        kit = directory / "reel.zip"
        self.write(
            "copy.json",
            {"Instagram Reels": {"account": "example", "visibility": "Public"}},
        )
        for video in (b"other", (self.root / "final.mp4").read_bytes()):
            with zipfile.ZipFile(kit, "w") as z:
                z.writestr("video.mp4", video)
                z.writestr("caption.txt", "review copy")
                z.writestr("comment.txt", "first comment")
                z.writestr("cover.jpg", b"new")
            self.write("kit/state.json", {"prepare": {"sha256": digest(kit)}})
            if video == b"other":
                with self.assertRaises(ValueError):
                    prepare(self.root, kit, self.root / "copy.json")
                continue
            prepare(self.root, kit, self.root / "copy.json")
            review = snapshot(self.root)[1]
            self.assertEqual(
                review["manifest"]["platforms"]["Instagram Reels"]["caption"],
                "review copy",
            )
            self.assertNotEqual(review["version"], self.action["version"])
            self.write("copy.json", {"Instagram Reels": {
                "account": "example", "visibility": "Public", "caption": "stale"
            }})
            with self.assertRaisesRegex(ValueError, "caption differs"):
                prepare(self.root, kit, self.root / "copy.json")
            kit.write_bytes(b"edited")
            with self.assertRaises(ValueError):
                prepare(self.root, kit, self.root / "copy.json")

    def test_revision_dispatch(self):
        from console.revise import dispatch, timeline
        from unittest.mock import patch

        with patch("subprocess.Popen") as launch:
            dispatch(self.root)
            self.assertFalse(launch.called)
            decide(
                self.root,
                dict(self.action, action="revise", note="Rework the opening", at=2),
            )
            dispatch(self.root)
            dispatch(self.root)
            self.assertEqual(launch.call_count, 1)
            self.assertNotIn("Rework the opening", str(launch.call_args))
            current, history = timeline(self.root)
            self.assertEqual(current, self.root)
            self.assertEqual(history[0]["review"]["at"], 2)
            self.assertEqual(len(history), 1)
            self.assertEqual(
                json.loads(
                    messages(self.root)[5]["updateDataModel"]["value"]["payload"]
                ),
                None,
            )

    def test_only_revisions_start_work(self):
        from console.revise import dispatch
        from unittest.mock import patch

        with patch("subprocess.Popen") as launch:
            for i, action in enumerate(["approve", "reject", "revise"]):
                decide(
                    self.root,
                    dict(self.action, action=action, revision=i, note="Rework"),
                )
                if action == "revise":
                    self.write("final.mp4", "edited")
                dispatch(self.root)
                self.assertFalse(launch.called)

    def test_follow_child_and_revoke_original(self):
        from console.revise import dispatch, timeline, folder
        import shutil
        from unittest.mock import patch

        original = decide(
            self.root, dict(self.action, action="revise", note="Change it")
        )
        with patch("subprocess.Popen"):
            dispatch(self.root)
        job = folder(self.root, 1, original["version"])
        child = job / "task" / "runs" / "child"
        child.mkdir(parents=True)
        for name in [
            "state.json",
            "final.mp4",
            "speech.zip",
            "story.json",
            "cover.jpg",
            "visual.json",
            "destinations.json",
        ]:
            shutil.copyfile(self.root / name, child / name)
        self.events[0]["time"] = 2
        (child / "live.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in self.events)
        )
        record = job / "comparison.json"
        record.write_text(json.dumps({"hashes": [original["sha256"], "wrong"]}))
        current, history = timeline(self.root)
        self.assertNotIn("comparison", history[0])
        self.assertEqual(current, child)
        from console.server import task_summary

        summary, _ = task_summary(self.root)
        metrics = summary["task"]
        self.assertEqual(metrics["iterations"], 2)
        self.assertEqual(metrics["id"], self.root.name)
        self.assertEqual(metrics["revisions"], 1)
        self.assertEqual(metrics["state"], "Awaiting review")
        self.assertEqual(len(history), 1)
        with self.assertRaises(ValueError):
            decide(current, self.action)
        self.assertIsNone(snapshot(current)[1]["decision"])

    def test_worker_refuses_unverified_opening(self):
        from console.revise import package
        from unittest.mock import patch

        self.write("source.json", {"sha256": "source"})
        for passes, hashes in [
            (False, ["source", self.manifest["sha256"]]),
            (True, ["source", "wrong-cut"]),
        ]:
            self.write(
                "comparison.json",
                {"results": {"B": {"meets": passes}}, "hashes": hashes},
            )
            with patch("subprocess.run") as runner:
                with self.assertRaises(ValueError):
                    package(self.root, self.root, self.root)
                self.assertFalse(runner.called)
