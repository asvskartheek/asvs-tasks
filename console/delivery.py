"""Local observations only. Never calls a platform or triggers a share."""

import argparse
import fcntl
import json
from pathlib import Path
import re
import time

LINKS = {
    "Instagram Reels": r"https://www\.instagram\.com/(?:reel|p)/[\w-]+/?",
    "YouTube Shorts": r"https://www\.youtube\.com/shorts/[\w-]{11}",
}
FLOW = ("approved", "sharing", "published", "verified")


def progress(decision, events):
    if not decision or decision["action"] != "approve":
        return {}
    result = {
        name: dict(status="approved", time=decision["time"])
        for name in decision["targets"]
    }
    for e in events:
        name = e.get("platform")
        if name not in result or name not in LINKS:
            continue
        old = result[name]
        if (
            e.get("version") != decision["version"]
            or e.get("approved_at") != decision["time"]
            or e.get("sha256") != decision["sha256"]
        ):
            continue
        state = e.get("status")
        if (
            state not in FLOW
            or FLOW.index(state) != FLOW.index(old["status"]) + 1
            or e["time"] < old["time"]
        ):
            continue
        if state != "sharing" and not re.fullmatch(LINKS[name], e.get("url") or ""):
            continue
        if state == "verified" and e["url"] != old["url"]:
            continue
        result[name] = dict(
            status=state,
            time=e["time"],
            url=e.get("url") if state != "sharing" else None,
        )
    return result


def record(root, platform, status, version, url=None):
    if __package__:
        from .server import family, lines, snapshot
    else:
        from server import family, lines, snapshot
    run = family(root)[0]
    with (run / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _, review = snapshot(run)
        decision = review and review["decision"]
        if (
            not decision
            or decision["action"] != "approve"
            or version != decision["version"]
            or platform not in decision["targets"]
        ):
            raise ValueError("No current approval for this cut and platform")
        path = run / "delivery.jsonl"
        events = lines(path)
        if status == "sharing" and any(
            e["platform"] == platform and e["sha256"] == decision["sha256"]
            for e in events
        ):
            raise ValueError(
                "Already attempted. Reconcile the platform before retrying."
            )
        row = dict(
            version=version,
            approved_at=decision["time"],
            sha256=decision["sha256"],
            platform=platform,
            status=status,
            url=url,
            time=time.time(),
        )
        if (
            progress(decision, events + [row])[platform]["time"] != row["time"]
            or status == "approved"
            or (status == "sharing" and url)
        ):
            raise ValueError("Unexpected delivery transition or permalink")
        with path.open("a") as stream:
            stream.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("platform", choices=list(LINKS))
    parser.add_argument("status", choices=FLOW[1:])
    parser.add_argument("version")
    parser.add_argument("url", nargs="?")
    args = parser.parse_args()
    record(**vars(args))
