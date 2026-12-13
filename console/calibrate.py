"""Measure new advisory questions on the previous owner-reviewed script, outside production."""

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "create-video"))
from observations import screen
from lessons import records


def replay(job):
    """Measure negative controls separately. Never call a model for a rejected fixture."""
    from lessons import enforce
    import time

    rows = []
    for rule in records():
        kind = rule["kind"]
        if kind not in ("opening", "draft", "frames", "cut", "mix"):
            continue
        before = time.perf_counter()
        try:
            enforce(kind, rule["target"])
        except SystemExit as exc:
            if not str(exc).startswith("Correct the previously rejected"):
                raise
            rows.append(dict(id=rule["id"], seconds=time.perf_counter() - before))
        else:
            raise ValueError("Missed negative control for " + kind)
    tmp = job / "controls.tmp"
    tmp.write_text(json.dumps(rows))
    tmp.replace(job / "controls.json")


def baseline(job):
    parent = job.parents[1]
    source = json.loads((job / "source.json").read_text())
    if source["action"] != "revise" or not os.getenv("ASVS_D1_MODEL"):
        return
    probes = [r for r in records() if r["kind"] == "probe"]
    if not probes:
        return
    state = json.loads((parent / "state.json").read_text())
    raw = (parent / "story.json").read_bytes()
    if (
        hashlib.sha256(raw).hexdigest() != state["script"]["sha256"]
        or source["sha256"] != state["render"]["sha256"]
    ):
        raise ValueError("Stale calibration source")
    with tempfile.TemporaryDirectory(dir=job) as tmp:
        log = Path(tmp) / "baseline.jsonl"
        previous = os.environ.get("ASVS_CHECK_LOG")
        try:
            os.environ["ASVS_CHECK_LOG"] = str(log)
            screen(json.loads(raw))
        finally:
            if previous is None:
                os.environ.pop("ASVS_CHECK_LOG", None)
            else:
                os.environ["ASVS_CHECK_LOG"] = previous
        batch = json.loads(log.read_text().splitlines()[-1])
        if batch.get("questions"):
            batch["sha256"] = source["sha256"]
            out = Path(tmp) / "baseline.json"
            out.write_text(json.dumps(batch))
            out.replace(job / "baseline.json")


if __name__ == "__main__":
    baseline(Path(sys.argv[1]).resolve())
