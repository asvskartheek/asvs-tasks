import hashlib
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


class Instagram(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        build(base / "post-instagram", self.root / "task.zip")
        with zipfile.ZipFile(self.root / "task.zip") as z:
            z.extractall(self.root)
        self.request = json.loads((self.root / "example.json").read_text())
        self.request["sha256"] = "a" * 64

    def invoke(self, *args, ok=True):
        (self.root / "request.json").write_text(json.dumps(self.request))
        result = subprocess.run([sys.executable, "-I", *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout

    def test_resume(self):
        args = ("receipt.py", "request.json", "creator")
        url = "https://www.instagram.com/reel/example/"
        self.invoke(*args, "published", url, ok=False)
        self.invoke(*args, "sharing")
        self.invoke(*args, "sharing", ok=False)
        self.invoke(*args, "published", url)
        self.invoke(*args, "commenting", url + "bad", ok=False)
        self.invoke(*args, "commenting", url)
        self.invoke(*args, "commenting", url, ok=False)
        self.invoke(*args, "verified", url)

    def test_package(self):
        video = self.root / "sample.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=180x320:duration=2", "-c:v", "libx264",
                        str(video)], check=True)
        self.request.update(video=str(video), sha256=hashlib.sha256(video.read_bytes()).hexdigest())
        args = ("runtime.py", "run", "request.json")
        result = json.loads(self.invoke(*args).splitlines()[-1])
        with zipfile.ZipFile(result["outputs"]["prepare"]) as z:
            self.assertEqual(z.read("video.mp4"), video.read_bytes())
            self.assertEqual(z.read("comment.txt").decode(), self.request["comment"])
            self.assertTrue(z.read("cover.jpg").startswith(b"\xff\xd8"))
        self.request["caption"] = " "
        self.invoke(*args, ok=False)
        self.request["caption"] = "Updated"
        self.request["sha256"] = "0" * 64
        self.invoke(*args, ok=False)


if __name__ == "__main__":
    unittest.main()
