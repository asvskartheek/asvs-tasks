"""Re-measure local checks for existing outputs without changing their review status."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from server import digest, lines, read

VIDEO = Path(__file__).resolve().parents[1] / "create-video"


def probe(root):
    first = next(
        e for e in reversed(lines(root / "live.jsonl")) if e["status"] == "started"
    )
    state = read(root / "state.json")
    hashes = {}
    with tempfile.TemporaryDirectory(dir=root) as temp:
        work = Path(temp)
        for key, file in [
            ("script", "story.json"),
            ("voice", "speech.zip"),
            ("render", "final.mp4"),
        ]:
            shutil.copyfile(root / file, work / file)
            hashes[key] = digest(work / file)
            if hashes[key] != state[key]["sha256"]:
                raise ValueError("Changed " + file)
        (work / "input.json").write_text(json.dumps(first["request"]))
        log = work / "measurements.jsonl"
        env = dict(os.environ, ASVS_CHECK_LOG=str(log), HF_HUB_OFFLINE="1")
        env.setdefault(
            "ASVS_VIDEO_PROFILE",
            str(Path.home() / ".config/asvs-tasks/create-video.json"),
        )
        for step in ("voice_check.py", "video_check.py", "observations.py"):
            if step == "observations.py":
                command = [env["ASVS_D1_PYTHON"], "-I", VIDEO / step, "screen"]
            else:
                command = [VIDEO / ".venv/bin/python", "-I", VIDEO / step]
            result = subprocess.run(
                command,
                cwd=work,
                input=(work / "story.json").read_bytes(),
                env=dict(env, ASVS_CHECK_STEP=step),
                timeout=60,
                capture_output=True,
            )
            if result.returncode:
                if (
                    step == "voice_check.py"
                    and b"Unapproved pronunciation" in result.stderr
                ):
                    continue  # The live profile may differ from the original run.
                result.check_returncode()
        checks = [r for r in lines(log) if "seconds" in r]
        result = dict(start=first["time"], hashes=hashes, checks=checks)
        tmp = work / "local.json"
        tmp.write_text(json.dumps(result))
        tmp.replace(root / "local.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    probe(parser.parse_args().root.resolve())
