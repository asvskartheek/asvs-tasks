"""Re-measure local checks for existing outputs without changing their review status."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

if __package__:
    from .server import digest, lines, read
else:
    from server import digest, lines, read

VIDEO = Path(__file__).resolve().parents[1] / "create-video"


def probe(root, batch=False):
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
        failure = None
        if batch:
            if not env.get("ASVS_D1_PYTHON") or not env.get("ASVS_D1_MODEL"):
                raise ValueError("Configure local D1 before calibration")
            # Calibrate only on previously verified, hash-matched script and render inputs.
            current = lines(root / "live.jsonl")
            for stage in ("script", "render"):
                event = next(e for e in reversed(current) if e.get("step") == stage)
                if (
                    event["time"] < first["time"]
                    or event["status"] not in ("passed", "rechecked", "reused")
                    or event.get("sha256") != hashes[stage]
                ):
                    raise ValueError("Missing verified input for " + stage)
            import sys

            sys.path.insert(0, str(VIDEO))
            from visual_review import samples
            import contextlib

            with contextlib.chdir(work):
                frame = next(data for t, data in samples(first["request"]) if t == 0.75)
                for step, data in [
                    ("story_check.py", read(work / "story.json")),
                    ("visual_review.py", frame),
                ]:
                    result = subprocess.run(
                        [
                            env["ASVS_D1_PYTHON"],
                            "-I",
                            VIDEO / "observations.py",
                            "screen" if step == "story_check.py" else "frame",
                        ],
                        input=json.dumps(data),
                        text=True,
                        env=dict(env, ASVS_CHECK_STEP=step),
                        capture_output=True,
                        timeout=60,
                    )
                    if result.returncode:
                        failure = result
                        break
        for step in (
            () if batch else ("voice_check.py", "video_check.py", "observations.py")
        ):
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
                # Keep the failure evidence and stop before any later work.
                if not any(
                    row.get("step") == step and row["status"] in ("failed", "flagged")
                    for row in lines(log)
                ):
                    result.check_returncode()
                failure = result
                break
        checks = [r for r in lines(log) if "seconds" in r]
        result = dict(start=first["time"], hashes=hashes, checks=checks)
        tmp = work / "local.json"
        tmp.write_text(json.dumps(result))
        if checks:
            tmp.replace(root / ("calibration.json" if batch else "local.json"))
        if failure is not None:
            failure.check_returncode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--batch", action="store_true")
    args = parser.parse_args()
    probe(args.root.resolve(), args.batch)
