"""Offline contract and stage checks. No model calls, credentials or remote compute."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
import yaml

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from pack import build

class Video(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        archive = self.root/"create-video.zip"
        build(BASE/"create-video",archive)
        with zipfile.ZipFile(archive) as z:
            z.extractall(self.root)
        self.request = {"topic":"How shadows work","length":"18s","format":"reel"}
        self.env = dict(os.environ, ASVS_VIDEO_PROFILE=str(self.root/"absent.json"))

    def cli(self, action, expected, obj=None):
        (self.root/"request.yaml").write_text(yaml.safe_dump(obj or self.request))
        p = subprocess.run([sys.executable,"-I","runtime.py",action,"request.yaml"],
                           cwd=self.root, env=self.env, text=True, capture_output=True, timeout=10)
        self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
        return json.loads(p.stdout)

    def test_contract(self):
        for fmt in ["reel","youtube"]:
            for length in [18,"2min","1:30","90 seconds","1m30s"]:
                plan = self.cli("estimate",0,dict(self.request,format=fmt,length=length))
                self.assertEqual([s["step"] for s in plan["forecast"]["steps"]],["script","voice","render","visual-review"])
        self.assertFalse((self.root/"runs").exists())

    def test_wrong_inputs(self):
        for obj in [dict(self.request,topic="  "),dict(self.request,format="square"),
                    dict(self.request,seconds=10),dict(self.request, length="2:80"),
                    dict(self.request,length=True),dict(self.request,length=0),
                    {"topic":"test","length":"18s"},dict(self.request,length=181)]:
            self.cli("run",2,obj)
        self.assertFalse((self.root/"runs").exists())

    def test_profile_missing_blocks(self):
        self.cli("onboard",2)
        result=self.cli("run",3)
        self.assertEqual(result["step"],"script")
        self.assertEqual(len(result["events"]),1)
        self.assertIn("profile",result["events"][0]["reason"])

    def test_bad_story_blocked_before_agent_or_modal(self):
        (self.root/"input.json").write_text(json.dumps(dict(self.request,length=18)))
        (self.root/"story.json").write_text(json.dumps(dict(self.request,length=18,scenes=[])))
        p=subprocess.run([sys.executable,"-I","story_check.py"],cwd=self.root,env=self.env,
                         text=True,capture_output=True)
        self.assertIn("Expected 3 scenes",p.stderr)

    def test_unchanged_directed_draft_stops_before_agent(self):
        import runpy
        story = runpy.run_path(str(self.root/"weights.py"))["STORY"]
        request = {k:story[k] for k in ("topic","format","length")}
        (self.root/"input.json").write_text(json.dumps(request))
        (self.root/"previous.json").write_text(json.dumps(story))
        result = subprocess.run([sys.executable,"-I","script.py"],cwd=self.root,
                                env=self.env,text=True,capture_output=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("needs an edit",result.stderr)
        self.assertFalse((self.root/"story.json").exists())

    def test_wrong_spoken_line_blocked(self):
        import hashlib
        (self.root/"absent.json").write_text(json.dumps(dict(agent=[sys.executable], home=str(self.root),
              volume="dummy",voice_path="sample",voice_sha256="a"*64,
              instructions="Pocket TTS pronunciation https://example.org/")))
        story=json.dumps({"scenes":[{"line":"One line."}],"names":[]}).encode()
        (self.root/"story.json").write_bytes(story)
        with zipfile.ZipFile(self.root/"speech.zip","w") as z:
            z.writestr("voice.json", json.dumps(dict(engine="pocket-tts",route="modal",
                        voice_sha256="a"*64,story_sha256=hashlib.sha256(story).hexdigest(),lines=["Another line."])))
            z.writestr("000.wav",b"")
        p=subprocess.run([sys.executable,"-I","voice_check.py"],cwd=self.root,env=self.env,
                         text=True,capture_output=True)
        self.assertIn("Speech text differs",p.stderr)

    def test_wrong_voice_blocked(self):
        (self.root/"absent.json").write_text(json.dumps(dict(agent=[sys.executable], home=str(self.root),
              volume="dummy",voice_path="sample",voice_sha256="a"*64,
              instructions="Pocket TTS pronunciation https://example.org/")))
        (self.root/"story.json").write_text(json.dumps({"scenes":[{}]}))
        with zipfile.ZipFile(self.root/"speech.zip","w") as z:
            z.writestr("voice.json", json.dumps(dict(engine="other",route="modal",
                        voice_sha256="a"*64,story_sha256="0"*64)))
        p=subprocess.run([sys.executable,"-I","voice_check.py"],cwd=self.root,env=self.env,
                         text=True,capture_output=True)
        self.assertIn("Wrong voice",p.stderr)


    def test_portable_analysis_stops_before_eleventh_run(self):
        for _ in range(10):
            self.assertEqual(self.cli("run",3)["step"],"script")
        live=next((self.root/"runs").glob("*/live.jsonl"))
        before=live.read_bytes()
        blocked=self.cli("run",3)
        self.assertEqual(blocked["step"],"analysis")
        self.assertEqual(live.read_bytes(),before)
        report=self.cli("analysis",0)["windows"][0]
        self.assertEqual(report["last"],10)
        cmd=[sys.executable,"-I","runtime.py","analysis","request.yaml","--record"]
        for key,code in [("stale",2),(report["id"],0)]:
            result=subprocess.run(cmd+[key,"Missing profile","Configure locally","Test preflight"],
                cwd=self.root,env=self.env,capture_output=True,text=True)
            self.assertEqual(result.returncode,code,result.stdout+result.stderr)
        self.assertEqual(self.cli("run",3)["step"],"script")

if __name__=="__main__":
    unittest.main()
