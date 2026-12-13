"""Append task events for an agent or a CLI without starting any work."""

import argparse
import fcntl
from graphlib import TopologicalSorter
import json
from pathlib import Path
import time


def record(root, action, step=None, evidence=None, plan=None):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "live.jsonl").open("a+") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        file.seek(0)
        events = [json.loads(line) for line in file]
        now = time.time()
        if action == "start":
            if events and (
                "step" in events[-1]
                or events[-1]["status"] not in ("passed", "blocked")
            ):
                raise ValueError("Iteration already open")
            steps = plan["steps"]
            deps = {s["step"]: s["needs"] for s in steps}
            if (
                not steps
                or len(deps) != len(steps)
                or any(set(v) - deps.keys() for v in deps.values())
            ):
                raise ValueError("Invalid task dependencies")
            TopologicalSorter(deps).prepare()
            for s in steps:
                s.update(basis="initial", mode="generate")
                if s["seconds"] <= 0:
                    raise ValueError("Expected positive estimates")
            rows = [
                dict(
                    status="started",
                    parallel=True,
                    request={"topic": plan["title"]},
                    forecast={"steps": steps},
                )
            ]
        else:
            if not events or (
                "step" not in events[-1] and events[-1]["status"] != "started"
            ):
                raise ValueError("No open iteration")
            start = max(i for i, e in enumerate(events) if e["status"] == "started")
            deps = {s["step"]: s["needs"] for s in events[start]["forecast"]["steps"]}
            latest = {e["step"]: e for e in events[start + 1 :]}
            passed = {k for k, v in latest.items() if v["status"] == "passed"}
            if step not in deps or set(deps[step]) - passed:
                raise ValueError("Unknown step or unfinished dependencies")
            previous = latest.get(step, {}).get("status")
            if action not in {
                None: {"running"},
                "running": {"verifying", "failed"},
                "verifying": {"passed", "failed"},
            }.get(previous, set()):
                raise ValueError("Invalid transition")
            row = dict(step=step, status=action)
            rows = [row]
            if action in {"passed", "failed"}:
                if not evidence or not evidence.strip():
                    raise ValueError("Evidence required")
                row["evidence" if action == "passed" else "reason"] = evidence
                row["seconds"] = now - next(
                    e["time"] for e in events[start + 1 :] if e["step"] == step
                )
                if action == "failed":
                    rows.append(dict(status="blocked"))
                elif passed | {step} == deps.keys():
                    rows.append(dict(status="passed"))
        file.write("".join(json.dumps(dict(row, time=now)) + "\n" for row in rows))
        file.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "action", choices=["start", "running", "verifying", "passed", "failed"]
    )
    parser.add_argument("step", nargs="?")
    parser.add_argument("evidence", nargs="?")
    parser.add_argument("--plan", type=Path)
    a = parser.parse_args()
    record(
        a.root,
        a.action,
        a.step,
        a.evidence,
        json.loads(a.plan.read_text()) if a.plan else None,
    )
