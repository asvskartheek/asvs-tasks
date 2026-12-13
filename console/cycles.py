"""Inspect complete ten-iteration windows across the task's revision history."""

from collections import Counter
from pathlib import Path
import hashlib, json, re, sys, time


def error_profile(attempts):
    """Separate input changes, score changes and localized evidence."""
    identities = {}
    ratings = []
    cited = []
    for attempt in attempts:
        for stage in attempt["stages"]:
            if stage.get("sha256"):
                identities.setdefault(stage["name"], set()).add(stage["sha256"])
            for obs in stage.get("observations", []):
                scores = obs.get("scores") or []
                if not scores:
                    continue
                ratings.append(tuple(sorted((s["name"], s["score"]) for s in scores)))
                for score in scores:
                    if score.get("status") == "failed":
                        cited.append(
                            dict(
                                iteration=attempt["iteration"],
                                name=score["name"],
                                at=score.get("at"),
                                evidence=score.get("evidence"),
                            )
                        )
    return dict(
        variants={k: len(v) for k, v in identities.items()},
        reviews=len(ratings),
        patterns=len(set(ratings)),
        cited=cited,
    )


def window(attempts):
    counts = Counter()
    shots = Counter()
    durations = Counter()
    priced = []
    calls = 0
    for a in attempts:
        causes = set()
        for stage in a["stages"]:
            durations[stage["name"]] += (
                stage.get("end", stage["start"]) - stage["start"]
            )
            for check in stage.get("observations", []):
                if check["method"] == "Agent":
                    calls += 1
                    if check.get("usd") is not None:
                        priced.append(check["usd"])
            if stage["status"] not in ("failed", "timeout", "check_failed"):
                continue
            reason = stage.get("reason") or ""
            if "needs an edit before another review" in reason:
                continue
            failures = re.findall(
                r"(composition|hook|specificity|progression) [0-2]/4 at ([\d.]+)s",
                reason,
                re.I,
            )
            # Structured verdicts survive truncated diagnostics and reporting failures.
            verdicts = [
                (score["name"], score["at"])
                for r in stage.get("observations", [])
                for score in r.get("scores", [])
                if score.get("status") == "failed" and score.get("at") is not None
            ]
            failures = verdicts or failures
            if failures:
                for name, t in failures:
                    causes.add(name.lower())
                    shots[f"{name.lower()} at {t}s"] += 1
            else:
                causes.add(
                    stage["name"]
                    + " · "
                    + (
                        stage.get("loopback")
                        or a.get("failure", {}).get("method", "unknown")
                    )
                )
        counts.update(sorted(causes))
    digest = hashlib.sha256(
        json.dumps(
            [
                [
                    a["start"],
                    a["end"],
                    [
                        (s["name"], s.get("reason"), s.get("sha256"))
                        for s in a["stages"]
                    ],
                ]
                for a in attempts
            ]
        ).encode()
    ).hexdigest()
    return dict(
        profile=error_profile(attempts),
        id=digest,
        first=attempts[0]["iteration"],
        last=attempts[-1]["iteration"],
        seconds=sum(a["end"] - a["start"] for a in attempts),
        between=sum(
            max(0, b["start"] - a["end"]) for a, b in zip(attempts, attempts[1:])
        ),
        verified=sum(a["status"] == "Verified" for a in attempts),
        causes=counts.most_common(),
        shots=shots.most_common(4),
        stages=dict(durations),
        calls=calls,
        priced=len(priced),
        usd=sum(priced) if priced else None,
    )


def overview(root, attempts):
    path = root / "analysis.jsonl"
    entries = (
        [json.loads(s) for s in path.read_text().splitlines(True) if s.endswith("\n")]
        if path.exists()
        else []
    )
    decisions = {
        d["id"]: d
        for d in entries
        if all(
            isinstance(d.get(k), str) and d[k].strip()
            for k in ("diagnosis", "change", "test")
        )
    }
    result = []
    for i in range(0, len(attempts) - 9, 10):
        batch = attempts[i : i + 10]
        if any("end" not in r for r in batch):
            break
        report = window(batch)
        report["review"] = decisions.get(report["id"])
        result.append(report)
    # Keep ten-run windows aligned. A run of unchanged failing scores
    # also warrants a strategy decision between those scheduled windows.
    tail = attempts[len(result) * 10 :]
    if len(tail) >= 3 and all("end" in r for r in tail):
        same = None
        for n, a in enumerate(reversed(tail), 1):
            failed = {
                (score["name"], score["score"], score["minimum"])
                for stage in a["stages"]
                for row in stage.get("observations", [])
                for score in row.get("scores", [])
                if score["status"] == "failed"
            }
            same = failed if same is None else same & failed
            if not same:
                break
            if n >= 3:
                report = window(tail[-n:])
                report["plateau"] = sorted(same)
                report["id"] = hashlib.sha256(
                    json.dumps([report["id"], report["plateau"]]).encode()
                ).hexdigest()
                report["review"] = decisions.get(report["id"])
                if n == 3:
                    result.append(report)
                else:
                    result[-1] = report
                if report["review"]:
                    break
    # An investigation is evidence, never a decision to resume.
    audit = root / "diagnoses.jsonl"
    if audit.exists():
        findings = {
            r["id"]: r
            for r in (
                json.loads(line)
                for line in audit.read_text().splitlines(True)
                if line.endswith("\n")
            )
        }
        for report in result:
            report["diagnosis"] = findings.get(report["id"])
    return result


def root_of(job):
    root = job.parents[1]
    while (
        root.parent.name == "runs"
        and root.parents[1].name == "task"
        and root.parents[3].name == "revisions"
    ):
        root = root.parents[4]
    return root


def guard(job):
    if __package__:
        from .server import task_summary
    else:
        from server import task_summary
    root = root_of(job)
    if not (root / "live.jsonl").exists():
        return
    require_analysis(task_summary(root)[0]["cycles"])


def require_analysis(reports):
    for report in reports:
        if not report["review"]:
            raise ValueError(
                f"Analyze iterations {report['first']}–{report['last']} before another run"
            )


def record(root, number, diagnosis, change, test):
    if __package__:
        from .server import task_summary
    else:
        from server import task_summary
    report = next(r for r in task_summary(root)[0]["cycles"] if r["last"] == number)
    if not all(v.strip() for v in (diagnosis, change, test)):
        raise ValueError("Incomplete analysis")
    entry = dict(
        id=report["id"], time=time.time(), diagnosis=diagnosis, change=change, test=test
    )
    with (root / "analysis.jsonl").open("a") as f:
        f.write(json.dumps(entry) + "\n")


if __name__ == "__main__":
    record(Path(sys.argv[1]).resolve(), int(sys.argv[2]), *sys.argv[3:])


def admit(root, action, record_args=None):
    """Apply the same review windows to a portable CLI and nested revisions."""

    def rows(path):
        if path.exists():
            for line in path.read_text().splitlines(True):
                if line.endswith("\n"):
                    yield json.loads(line)

    chain = [root]
    while (
        len(root.parents) > 4
        and root.parents[1].name == "task"
        and root.parents[3].name == "revisions"
    ):
        root = root.parents[4]
        chain.append(root)
    attempts = []
    for folder in reversed(chain):
        records = {c["id"]: c for c in rows(folder / "checks.jsonl")}
        for e in rows(folder / "live.jsonl"):
            if e["status"] == "started":
                attempts.append(
                    dict(iteration=len(attempts) + 1, start=e["time"], stages=[])
                )
            elif "step" not in e:
                attempts[-1].update(
                    end=e["time"],
                    status="Verified" if e["status"] == "passed" else e["status"],
                )
            elif e["status"] == "running":
                attempts[-1]["stages"].append(
                    dict(name=e["step"], start=e["time"], status="running")
                )
            elif e["status"] != "verifying":
                stage = attempts[-1]["stages"][-1]
                stage.update(
                    end=e["time"],
                    status=e["status"],
                    reason=e.get("reason"),
                    sha256=e.get("sha256"),
                    loopback=e.get("loopback"),
                    observations=[
                        c
                        for c in records.values()
                        if stage["start"] <= c["start"] <= e["time"]
                    ],
                )
    for a in attempts:
        if "end" not in a:
            a.update(
                status="Interrupted",
                end=max([a["start"]] + [s.get("end", s["start"]) for s in a["stages"]]),
            )
    reports = overview(root, attempts)
    if record_args:
        key, diagnosis, change, test = record_args
        if (
            action != "analysis"
            or not all(v.strip() for v in record_args)
            or not any(r["id"] == key and not r["review"] for r in reports)
        ):
            raise ValueError(
                "Expected a pending analysis ID, diagnosis, change and test"
            )
        with (root / "analysis.jsonl").open("a") as f:
            f.write(
                json.dumps(
                    dict(
                        id=key,
                        time=time.time(),
                        diagnosis=diagnosis,
                        change=change,
                        test=test,
                    )
                )
                + "\n"
            )
        reports = overview(root, attempts)
    pending = [r for r in reports if not r["review"]]
    if action == "analysis":
        return dict(status="analysis", windows=reports)
    if pending:
        return dict(
            status="blocked",
            step="analysis",
            reason="Analyze the failed iterations before another run",
            windows=pending,
        )
