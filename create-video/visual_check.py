"""Fail closed before handoff. Scores are independent floors, never an average."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider import fingerprint, stop

FLOORS = {"hook": 3, "specificity": 3, "composition": 3, "progression": 3}


def check_frames(report, video, length):
    if report.get("video") != video:
        stop("Visual review belongs to a different render")
    times = report.get("times")
    if (not isinstance(times, list) or len(times) < 12 or
            any(type(t) not in (int, float) or not 0 <= t < length for t in times) or
            sorted(set(times)) != times or times[0] != 0 or times[-1] < length-1):
        stop("Incomplete visual sample")
    return times


def verify(report, video, length, *, result=None):
    times=check_frames(report,video,length)
    scores, failures = {}, []
    for key, minimum in FLOORS.items():
        item = report["criteria"].get(key)
        if not isinstance(item, dict):
            stop("Missing visual criterion " + key)
        score, at = item.get("score"), item.get("at")
        if (type(score) is not int or not 0 <= score <= 4 or
                type(at) not in (int, float) or at not in times or (key == "hook" and at > 1) or
                not isinstance(item.get("evidence"), str) or len(item["evidence"].strip()) < 12):
            stop("Invalid visual evidence for " + key)
        scores[key] = score
        if score < minimum:
            fix = item.get("fix")
            if not isinstance(fix, str) or not fix.strip():
                stop("Missing revision for " + key)
            failures.append(f"{key} {score}/4 at {at}s: {fix[:130]}")
        if result is not None:
            result.setdefault("scores",[]).append(dict(
                id=result.get("id","review")+"-"+key,
                name=key.title(),method="Agent",score=score,minimum=minimum,at=at,
                status="passed" if score>=minimum else "failed",evidence=item["evidence"]))
    if failures:
        if result is not None:
            result["finding"]=", ".join(f'{s["name"]} {s["score"]}/4 (minimum {s["minimum"]}/4)' for s in result["scores"] if s["status"]=="failed")
        stop("Revise before human review. " + " | ".join(failures))
    return scores


if __name__ == "__main__":
    report = json.loads(Path("visual.json").read_text())
    request = json.loads(Path("input.json").read_text())
    print(json.dumps(verify(report, fingerprint("final.mp4"), request["length"])))
