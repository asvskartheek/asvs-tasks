"""Preview timed storyboard samples against the existing rubric. Cannot open approval."""

import base64, contextlib, json, os, runpy, sys, tempfile, time
from pathlib import Path

VIDEO = Path(__file__).resolve().parents[1] / "create-video"
sys.path.insert(0, str(VIDEO))
from observations import cascade, screen
from provider import fingerprint
from visual_review import RUBRIC, judge
from visual_check import FLOORS, verify


def preview(run, produce):
    job = run.parents[2]
    story = json.loads((run / "story.json").read_text())
    request = {k: story[k] for k in ("format", "length", "topic")}
    duration = story["length"]
    times = sorted(
        {
            0,
            0.75,
            1.5,
            duration - 0.5,
            *[round(duration * i / 10, 2) for i in range(1, 10)],
        }
    )
    if duration > 60:
        times = sorted(set(times).union(range(3, duration, 4)))

    def sample():
        state = json.loads(Path("state.json").read_text())
        for step, path in (("script", "story.json"), ("voice", "speech.zip")):
            if fingerprint(path) != state[step]["sha256"]:
                raise ValueError("Stale preview input")
        frames = produce({round(t * 24) for t in times})
        return [(t, base64.b64encode(frames[round(t * 24)]).decode()) for t in times]

    def examine(frames):
        return judge(
            request,
            frames,
            "Storyboard preflight. These are draft keyframes for critique only.\n"
            + RUBRIC,
        )

    with tempfile.TemporaryDirectory(dir=job) as tmp, contextlib.chdir(run):
        start = time.time()
        log = Path(tmp) / "checks.jsonl"
        os.environ.update(
            ASVS_CHECK_LOG=str(log), ASVS_LESSONS=str(job / "lessons.jsonl")
        )
        evidence = "Interrupted preview"
        ready = False
        try:
            scores = cascade(
                sample, lambda frames: screen(dict(frames)[0.75], True), examine
            )
            evidence = json.dumps({k: scores[k] for k in FLOORS})
            verify(
                dict(video="preview", times=times, criteria=scores), "preview", duration
            )
            ready = True
        finally:
            checks = []
            if log.exists():
                checks = list(
                    {
                        r["id"]: r
                        for r in map(json.loads, log.read_text().splitlines())
                    }.values()
                )
            for check in checks:
                if check["method"] == "Agent":
                    check["name"] = "Review sampled frames"
                    check["status"] = "passed" if ready else "failed"
            with (job / "previews.jsonl").open("a") as f:
                f.write(
                    json.dumps(
                        dict(
                            start=start,
                            seconds=time.time() - start,
                            ready=ready,
                            evidence=evidence,
                            checks=checks,
                        )
                    )
                    + "\n"
                )


if __name__ == "__main__":
    run = Path(sys.argv[1]).resolve()
    if run.parents[1].name != "task" or not (run.parents[2] / "source.json").is_file():
        raise SystemExit("Expected a revision run directory")
    preview(run, runpy.run_path(str(VIDEO / "render.py"))["produce"])
