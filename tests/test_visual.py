"""Visual handoff policy. No remote calls or generated media required."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
VIDEO = ROOT / "create-video"
sys.path.insert(0, str(VIDEO))
from visual_check import verify
from story_check import validate
from script import normalize_rectangles


def report():
    return dict(video="hash", times=list(range(18))+[17.5], criteria={
        name: dict(score=4, at=0, evidence="A moving silhouette fills the archway.",
                   fix="Show the silhouette crossing the doorway.")
        for name in ["hook", "specificity", "composition", "progression"]})


class Handoff(unittest.TestCase):
    def test_independent_floors(self):
        for name in report()["criteria"]:
            for bad in (1, 2, True, 5, "3"):
                r = report()
                r["criteria"][name]["score"] = bad
                with self.assertRaises(SystemExit):
                    verify(r, "hash", 18)

    def test_missing_stale_or_unseen_evidence(self):
        for bad in ("video", "times", "criteria", "at", "evidence"):
            r = report()
            if bad == "video":
                r["video"] = "other"
            elif bad == "times":
                r["times"] = [0]
            elif bad == "criteria":
                del r["criteria"]["specificity"]
            else:
                r["criteria"]["hook"][bad] = 8.5 if bad == "at" else ""
            with self.assertRaises(SystemExit):
                verify(r, "hash", 18)

    def test_runner_blocks_handoff_and_reuses_render(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            spec = yaml.safe_load((VIDEO/"task.yaml").read_text())
            spec["steps"] = spec["steps"][-2:]
            spec["steps"][0]["needs"] = []
            del spec["profile"], spec["probe"]
            for name in ("visual_check.py", *spec["helpers"], "example.json", "requirements.txt"):
                (root/name).write_bytes((VIDEO/name).read_bytes())
            (root/"task.yaml").write_text(yaml.safe_dump(spec))
            (root/"render.py").write_text('open("final.mp4","wb").write(b"fixture")')
            (root/"video_check.py").write_text("pass")
            r = report()
            r["video"] = hashlib.sha256(b"fixture").hexdigest()
            for score, code in ((1,3),(3,0)):
                r["criteria"]["specificity"]["score"] = score
                (root/"visual_review.py").write_text(
                    f'open("visual.json","w").write({json.dumps(r)!r})')
                p = subprocess.run([sys.executable, "-I", str(ROOT/"runtime/runtime.py"),
                                    "run", "example.json"], cwd=root,
                                   env={"ASVS_TASK_DIR":str(root)}, text=True, capture_output=True)
                self.assertEqual(p.returncode,code,p.stdout+p.stderr)
                result = json.loads(p.stdout)
                if code:
                    self.assertEqual(result["step"], "visual-review")
                    self.assertNotIn("outputs",result)
                    self.assertIn("specificity",result["events"][-1]["reason"])
                else:
                    self.assertEqual(result["events"][0]["status"],"reused")
                    self.assertIn("render",result["outputs"])

    def test_reversed_corners_keep_the_same_geometry(self):
        rect = ["rect","#ffffff",[50,60,10,20],[10,70,90,20]]
        flat = ["rect","#ff0000",[5,20,5,10]]
        scenes = [dict(art=[rect,flat])]
        normalize_rectangles(scenes)
        self.assertEqual(rect[2:], [[10,20,50,60],[10,20,90,70]])
        self.assertEqual(flat[2], [5,10,5,20])
        req = dict(format="reel",length=10,topic="How a door opens")
        scene = dict(background="#336699",line="A door opens on its hinges.",art=[rect]*4+[flat])
        with self.assertRaisesRegex(SystemExit,"Rectangle"):
            validate(req,dict(req,scenes=[scene,scene]))

    def test_slide_rejected_before_voice(self):
        req = dict(format="reel",length=10,topic="How a door opens")
        still = [["rect","#fefefe",[10,10,20,20]]]*5
        scene = dict(background="#336699",line="A door opens on its hinges.",art=still)
        with self.assertRaisesRegex(SystemExit,"Animate the subject"):
            validate(req,dict(req,scenes=[scene,scene]))
