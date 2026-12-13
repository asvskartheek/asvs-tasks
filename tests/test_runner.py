"""Run using the interpreter installed by create-video/task onboard."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base))
from pack import build


class PortableTask(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        archive = self.path/"sample.zip"
        build(base/"summarize", archive)
        with zipfile.ZipFile(archive) as z:
            z.extractall(self.path)

    def run_task(self, code=0):
        r = subprocess.run([sys.executable, "-I", "runtime.py", "run", "example.json"],
                           cwd=self.path, capture_output=True, text=True, timeout=8)
        self.assertEqual(r.returncode, code, r.stderr+r.stdout)
        return json.loads(r.stdout)

    def test_contract(self):
        output = Path(self.run_task()["outputs"]["count"])
        self.assertEqual(json.loads(output.read_text()), {"lines":2,"words":3})
        self.assertEqual(self.run_task()["events"][0]["status"],"reused")
        output.write_text("bad")
        self.assertEqual(self.run_task()["events"][0]["status"],"passed")
        (self.path/"check_counts.py").write_text("raise SystemExit(1)")
        self.assertEqual(self.run_task(3)["events"][0]["status"],"check_failed")

    def test_retry_with_rejected_draft_and_feedback(self):
        spec = self.path/"task.yaml"
        spec.write_text(spec.read_text().replace("attempts: 1", "attempts: 2").replace(
            "    worker:", "    revise_json: true\n    worker:"))
        source = self.path/"count.py"
        source.write_text("""
import os
from pathlib import Path
draft = Path("previous.json")
if not draft.exists():
    Path("counts.json").write_text('{"words":2,"lines":0}')
else:
    assert draft.read_text() == '{"words":2,"lines":0}'
    assert "Expected" in os.environ["TASK_FEEDBACK"]
    Path("counts.json").write_text('{"words":3,"lines":2}')
""")
        result = self.run_task()
        self.assertEqual([e["status"] for e in result["events"]], ["failed","passed"])
        self.assertFalse(list(self.path.rglob("previous.json")))

    def test_code_loop_rechecks_before_any_model(self):
        # The real worker loop receives the failed candidate and corrects it.
        # Spies are local and never invoke a provider.
        spec=self.path/"task.yaml"
        spec.write_text(spec.read_text().replace("attempts: 1","attempts: 2").replace("    worker:", "    revise_json: true\n    worker:"))
        import shutil
        shutil.copyfile(base/"create-video/observations.py",self.path/"observations.py")
        (self.path/"count.py").write_text("""
import os, json
from pathlib import Path
retry=Path("previous.json").exists()
if retry:
    assert "LOOPBACK[Code]" in os.environ["TASK_FEEDBACK"]
Path("counts.json").write_text(json.dumps({"corrected":retry}))
""")
        (self.path/"check_counts.py").write_text("""
import json, sys
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from observations import cascade
def log(name):
    with (root/"sequence").open("a") as stream: stream.write(name+"\\n")
def code():
    log("Code")
    if not json.loads(Path("counts.json").read_text())["corrected"]:
        raise ValueError("broken draft")
    return True
cascade(code, lambda _:log("D1"),lambda _:log("Agent"))
""")
        result=self.run_task()
        self.assertEqual((self.path/"sequence").read_text().splitlines(),["Code","Code","D1","Agent"])
        self.assertEqual(result["events"][0]["skipped"],["D1","Agent","Human"])
        self.assertEqual([e["status"] for e in result["events"]],["failed","passed"])

    def test_estimate(self):
        def estimate():
            data = subprocess.check_output([sys.executable, "-I", "runtime.py", "estimate", "example.json"], cwd=self.path)
            return json.loads(data)["forecast"]
        plan = estimate()
        self.assertFalse((self.path / "runs").exists())
        self.assertEqual(plan["steps"][0]["mode"], "generate")
        self.assertLess(plan["expected_finish"], plan["deadline"])
        run = self.run_task()
        self.assertIn("forecast_error_s",run)
        self.assertEqual(estimate()["steps"][0]["mode"], "reuse")
        self.run_task()
        self.assertEqual(estimate()["steps"][0]["samples"], 1)
        check = self.path / "check_counts.py"
        check.write_text(check.read_text()+"\n# review\n")
        self.assertEqual(estimate()["steps"][0]["mode"], "recheck")
        self.assertEqual(self.run_task()["events"][0]["status"], "rechecked")

    def test_inputs(self):
        (self.path/"example.json").write_text('{"text":"ok","unexpected":0}')
        self.run_task(2)
        self.assertFalse((self.path/"runs").exists())

    def test_worker_cannot_silently_edit_input(self):
        (self.path/"count.py").write_text("open('input.json','w').write('{}');open('counts.json','w').write('{}')")
        self.assertEqual(self.run_task(3)["events"][0]["reason"],"worker changed inputs")

    def test_cycle(self):
        spec = self.path/"task.yaml"
        spec.write_text(spec.read_text().replace("needs: []","needs: [count]"))
        self.run_task(2)

    def test_invalid_output(self):
        (self.path/"count.py").write_text("open('counts.json','w').write('{}')")
        self.assertIn("Expected", self.run_task(3)["events"][0]["reason"])

    def test_pack(self):
        a = build(base/"create-video", self.path/"first.zip")
        self.assertEqual(a,build(base/"create-video",self.path/"second.zip"))
        with zipfile.ZipFile(self.path/"first.zip") as z:
            for name in z.namelist():
                self.assertNotIn("/", name)
                self.assertNotIn(b"drive.google.com",z.read(name))
                self.assertNotIn(b"/Users/",z.read(name))


if __name__ == "__main__":
    unittest.main()
