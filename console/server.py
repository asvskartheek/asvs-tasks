"""Local, read-only task monitor plus a decision journal. No platform clients."""

import argparse
import gzip
from threading import Lock
import fcntl
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import time
from statistics import median

if __package__:
    from .delivery import progress
else:
    from delivery import progress

HERE = Path(__file__).resolve().parent
CATALOG = "https://asvs-tasks.invalid/catalog/task-v1.json"
PASS = {"passed", "reused", "rechecked"}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def key(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def read(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def lines(path):
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text().splitlines(True)
        if line.endswith("\n")
    ]


def snapshot(root, events=None):
    if events is None:
        events = lines(root / "live.jsonl")
    start = max(i for i, e in enumerate(events) if e["status"] == "started")
    first = events[start]
    state = read(root / "state.json", {})
    elapsed = (
        events[-1]["time"]
        if "step" not in events[-1] and len(events) > start + 1
        else time.time()
    ) - first["time"]
    attempts = []
    for e in events:
        if e["status"] == "started":
            attempts.append(dict(start=e["time"], status="running", stages=[]))
        elif "step" not in e:
            attempts[-1].update(status=e["status"], end=e["time"])
        elif e["status"] == "running":
            attempts[-1]["stages"].append(
                dict(
                    name=e["step"],
                    start=e["time"],
                    attempt=e.get("attempt", 1),
                    status="running",
                )
            )
        else:
            stage = attempts[-1]["stages"]
            stage = [s for s in stage if s["name"] == e["step"]]
            if stage:
                stage[-1].update(status=e["status"], reason=e.get("reason"))
                if e["status"] == "verifying":
                    stage[-1]["boundary"] = e["time"]
                else:
                    stage[-1]["end"] = e["time"]
                    stage[-1].update(
                        {
                            k: e[k]
                            for k in (
                                "evidence",
                                "sha256",
                                "bytes",
                                "child_cpu_s",
                                "loopback",
                                "skipped",
                            )
                            if k in e
                        }
                    )
    rows = []
    remaining = 0
    for plan in first["forecast"]["steps"]:
        name = plan["step"]
        history = [e for e in events[start:] if e.get("step") == name]
        last = history[-1] if history else {}
        status = last.get("status", "queued")
        duration = 0
        if history:
            end = time.time() if status in ("running", "verifying") else last["time"]
            duration = end - history[0]["time"]
        samples = [
            e["seconds"]
            for e in events[:start]
            if e.get("step") == name and e["status"] == "passed" and "seconds" in e
        ]
        observed = plan.get("mode") == "generate" and len(samples) >= 2
        estimate = round(median(samples[-5:]), 1) if observed else plan["seconds"]
        if status not in PASS:
            remaining += max(0, estimate - duration)
        evidence = last.get("evidence") or (
            state.get(name, {}).get("evidence") if status == "reused" else None
        )
        rows.append(
            dict(
                name=name,
                status=status,
                elapsed=round(duration, 2),
                estimate=estimate,
                basis="recent runs" if observed else plan["basis"],
                attempt=last.get("attempt", 1) if history else 0,
                bytes=last.get("bytes"),
                cpu=last.get("child_cpu_s"),
                evidence=evidence,
                failures=[
                    e["reason"]
                    for e in events
                    if e.get("step") == name and "reason" in e
                ],
            )
        )
    status = events[-1]["status"] if "step" not in events[-1] else "running"
    summary = dict(
        title=first["request"].get("topic", root.name),
        status=status,
        elapsed=round(elapsed, 1),
        remaining=round(remaining) if status in ("running", "started") else None,
        rows=rows,
        attempts=attempts,
        started=first["time"],
        now=time.time(),
        deadline=first["forecast"].get("deadline"),
    )
    review = None
    if status == "passed" and all(row["status"] in PASS for row in rows):
        review = checkpoint(root, state, first, events[start:])
    return summary, review


def checkpoint(root, state, first, events):
    manifest = read(root / "destinations.json")
    if not manifest:
        return None
    for step, file in [
        ("script", "story.json"),
        ("voice", "speech.zip"),
        ("render", "final.mp4"),
        ("visual-review", "visual.json"),
    ]:
        record = state.get(step, {})
        path = root / file
        event = next((e for e in reversed(events) if e.get("step") == step), {})
        if (
            event.get("status") not in PASS
            or event.get("sha256") != record.get("sha256")
            or not path.is_file()
            or path.is_symlink()
            or digest(path) != record.get("sha256")
        ):
            return None
    video = state["render"]["sha256"]
    report = read(root / "visual.json")
    if report["video"] != video or manifest["sha256"] != video:
        return None
    cover = root / "cover.jpg"
    if not cover.is_file() or cover.is_symlink() or digest(cover) != manifest["cover"]:
        return None
    journal = lines(root / "decisions.jsonl")
    version = key([first["time"], manifest, state["visual-review"]["sha256"]])
    current = journal[-1] if journal and journal[-1]["version"] == version else None
    return dict(
        version=version,
        revision=len(journal),
        manifest=manifest,
        decision=current,
        stale=bool(journal and not current),
        criteria=report["criteria"],
        length=first["request"]["length"],
    )


def decide(root, data):
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _, review = snapshot(root)
        if not review or any(data[k] != review[k] for k in ("version", "revision")):
            raise ValueError("Stale review")
        if any(
            v["status"] != "approved"
            for v in progress(
                review["decision"], lines(root / "delivery.jsonl")
            ).values()
        ):
            raise ValueError("Sharing already started")
        action = data["action"]
        targets = data.get("targets", [])
        note = data.get("note", "").strip()
        at = data.get("at", 0)
        if (
            action not in ("approve", "reject", "revise")
            or not 0 <= at <= review["length"]
        ):
            raise ValueError("Invalid decision")
        if action == "revise" and not note:
            raise ValueError("Describe the change")
        if not isinstance(targets, list) or (action == "approve" and not targets):
            raise ValueError("Choose destinations")
        selected = (
            {k: review["manifest"]["platforms"][k] for k in targets}
            if action == "approve"
            else {}
        )
        entry = dict(
            version=review["version"],
            time=time.time(),
            action=action,
            note=note,
            at=at,
            targets=selected,
            sha256=review["manifest"]["sha256"],
            cover=review["manifest"]["cover"],
        )
        with (root / "decisions.jsonl").open("a") as f:
            f.write(json.dumps(entry) + "\n")
        return entry


def family(root):
    if __package__:
        from .revise import timeline
    else:
        from revise import timeline
    return timeline(root)


def measure(attempts):
    """Keep phase boundaries and nested reviews distinct. Never replay a cache hit."""
    sources = {}
    checks = 0
    for a in attempts:
        a["checks"] = 0
        for stage in a["stages"]:
            status = stage["status"]
            if "end" not in stage:
                continue
            elapsed = max(0, stage["end"] - stage["start"])
            key = (stage["name"], stage.get("sha256"))
            if status == "reused":
                stage["reuse"] = elapsed
                stage["source"] = sources.get(key)
                continue
            if status in ("rechecked", "check_failed"):
                stage["verify"] = elapsed
            elif "boundary" in stage:
                stage["work"] = max(0, stage["boundary"] - stage["start"])
                stage["verify"] = max(0, stage["end"] - stage["boundary"])
            else:
                if status in ("failed", "timeout", "passed"):
                    stage["work"] = elapsed
                continue
            checks += 1
            stage["check"] = checks
            a["checks"] += 1
            if status in PASS and key[1]:
                sources[key] = a["iteration"]
            reason = stage.get("reason") or ""
            try:
                evidence = json.loads(stage.get("evidence") or "{}")
            except (ValueError, TypeError):
                evidence = {}
            if not isinstance(evidence, dict):
                evidence = {}
            if (
                stage["name"] == "script"
                and stage.get("loopback") not in ("Code", "D1")
                and (
                    "review" in evidence
                    or "Revise story:" in reason
                    or "Native pronunciation review required" in reason
                )
            ):
                stage["agent"] = "Story review"
            if stage["name"] == "visual-review" and (
                "hook" in evidence or "Revise before human review" in reason
            ):
                stage["agent"] = "Visual review"


def attach_checks(paths, attempts):
    """Match live records by stage interval and replays by iteration and output hashes."""
    for path in paths:
        records = {e["id"]: e for e in lines(path / "checks.jsonl")}
        for row in records.values():
            for a in reversed(attempts):
                if a["start"] > row["start"]:
                    continue
                for s in reversed(a["stages"]):
                    if (
                        row.get("step")
                        and row["step"] in {v["name"] for v in a["stages"]}
                        and row["step"] != s["name"]
                    ):
                        continue
                    if s["start"] <= row["start"] <= s.get("end", float("inf")):
                        if row["status"] == "running" and ("end" in s or "end" in a):
                            row["status"] = "interrupted"
                        s.setdefault("observations", []).append(row)
                        break
                break
        for file in ("local.json", "calibration.json"):
            local = read(path / file)
            if not local:
                continue
            for a in attempts:
                if a["start"] != local["start"]:
                    continue
                hashes = {
                    s["name"]: s.get("sha256")
                    for s in a["stages"]
                    if s["status"] in PASS
                }
                if all(
                    hashes.get(k) == local["hashes"].get(k) and hashes.get(k)
                    for k in ("render", "voice", "script")
                ):
                    a.setdefault("replay", []).extend(
                        dict(r, calibration=file == "calibration.json")
                        for r in local["checks"]
                    )


def reconcile(attempts):
    """The score belongs to the reviewer. Code only compares it to the floor."""
    for a in attempts:
        for stage in a["stages"]:
            items = stage.get("observations", [])
            if stage["name"] == "visual-review":
                agent = next(
                    (
                        r
                        for r in items
                        if r["method"] == "Agent" and r["name"] == "Visual assessment"
                    ),
                    None,
                )
                scores = [r for r in items if "score" in r and "minimum" in r]
                if agent and scores:
                    agent["call_status"] = agent["status"]
                    agent["scores"] = scores
                    misses = [r for r in scores if r["score"] < r["minimum"]]
                    if misses:
                        agent["status"] = "failed"
                        agent["finding"] = ", ".join(
                            f"{r['name']} {r['score']}/4 (minimum {r['minimum']}/4)"
                            for r in misses
                        )
                    elif stage["status"] in PASS:
                        agent["status"] = "passed"
                    stage["observations"] = [r for r in items if r not in scores]
        if not a["stages"]:
            continue
        last = a["stages"][-1]
        if last["status"] not in ("timeout", "failed", "check_failed"):
            continue
        if (last.get("reason") or "").endswith(
            "needs an edit before another review."
        ) and len(a["stages"]) > 1:
            last = a["stages"][-2]
        result = next(
            (
                r
                for r in reversed(last.get("observations", []))
                if r["status"] in ("failed", "flagged", "unparsed", "interrupted")
            ),
            None,
        )
        if last.get("loopback"):
            a["skipped"] = last.get("skipped", [])
            if not result or last["loopback"] != result["method"]:
                a["failure"] = dict(
                    method=last["loopback"],
                    reason=(last.get("reason") or "").split("] ")[-1][:135],
                )
                continue
        if result:
            a["failure"] = dict(
                method=result["method"],
                reason=result.get("finding", result["name"]),
                id=result["id"],
            )
        elif (
            last.get("agent")
            and "pronunciation" not in (last.get("reason") or "").lower()
        ):
            a["failure"] = dict(method="Agent", reason=last["agent"])
        else:
            a["failure"] = dict(
                method="Code" if last.get("check") else "Worker", reason=last["name"]
            )


def task_summary(root, *, sequential=False):
    """Fold the original and all its child attempts into one task."""
    current, history = family(root)
    parents = []
    cursor = current
    while cursor != root:
        parents.append(cursor)
        cursor = cursor.parents[4]
    events = [e for p in [root, *reversed(parents)] for e in lines(p / "live.jsonl")]
    summary, review = snapshot(current, events)
    summary["revisions"] = history
    journal = lines(current / "decisions.jsonl")
    decision = review.get("decision") if review else None
    latest = history[-1]["log"] if history else []
    worker = next((e for e in reversed(latest) if e["stage"] == "Revise reel"), {})
    attempts = summary["attempts"]
    now = summary["now"]
    for number, a in enumerate(attempts, 1):
        a["iteration"] = number
        a["revision"] = sum(r["review"]["time"] <= a["start"] for r in history)
        if a["status"] == "blocked":
            a["status"] = "Reworked" if number < len(attempts) else "Needs revision"
        elif a["status"] == "passed":
            a["status"] = "Verified"
        if number < len(attempts) and "end" not in a:
            a["status"] = "Interrupted"
            a["end"] = max(
                [a["start"]] + [s.get("end", s["start"]) for s in a["stages"]]
            )
    measure(attempts)
    attach_checks([root, *reversed(parents)], attempts)
    reconcile(attempts)
    if __package__:
        from .cycles import overview
    else:
        from cycles import overview
    summary["cycles"] = overview(root, attempts)
    summary["decisions"] = [
        d for p in [root, *reversed(parents)] for d in lines(p / "decisions.jsonl")
    ]
    if decision and decision["action"] in ("approve", "reject"):
        state = {"approve": "Approved", "reject": "Rejected"}[decision["action"]]
    elif decision and decision["action"] == "revise":
        state = (
            "Needs attention"
            if worker.get("status") == "failed"
            else "Revision requested"
        )
    elif summary["status"] in ("running", "started"):
        state = "Revising" if history else "Creating"
    elif worker.get("status") == "failed":
        state = "Needs attention"
    elif review:
        state = "Awaiting review"
    elif summary["status"] == "blocked":
        state = "Revising" if worker.get("status") == "running" else "Needs attention"
    else:
        state = "Preparing review" if history else "Verified"
    if state in ("Needs attention", "Revision requested") and any(
        not r["review"] for r in summary["cycles"]
    ):
        state = (
            "Paused after analysis"
            if all(c.get("diagnosis") for c in summary["cycles"] if not c["review"])
            else "Analysis due"
        )
    if (
        decision
        and decision["action"] == "revise"
        and latest
        and latest[-1]["status"] == "paused"
    ):
        state = "Revision paused"
    stages = [s for a in attempts for s in a["stages"]]
    delivery = progress(decision, lines(current / "delivery.jsonl"))
    if delivery and all(e["status"] == "verified" for e in delivery.values()):
        state = "Published"
    elif any(e["status"] != "approved" for e in delivery.values()):
        state = (
            "Verifying links"
            if all(e["status"] in ("published", "verified") for e in delivery.values())
            else "Publishing"
        )
    finish = (
        max(e["time"] for e in delivery.values())
        if state == "Published"
        else decision["time"]
        if state == "Rejected"
        else now
    )
    summary["delivery"] = delivery
    if state == "Verified" and not review and attempts[-1].get("end"):
        finish = attempts[-1]["end"]
    if review:
        review["delivery"] = delivery
    summary["task"] = dict(
        id=root.name,
        state=state,
        started=attempts[0]["start"],
        elapsed=max(0, finish - attempts[0]["start"]),
        active=sum(max(0, a.get("end", now) - a["start"]) for a in attempts),
        iterations=len(attempts),
        revisions=len(history)
        + int(
            bool(
                decision
                and decision["action"] == "revise"
                and (not history or history[-1]["review"] != decision)
            )
        ),
        renders=sum(s["name"] == "render" and s["status"] == "passed" for s in stages),
        retries=sum(
            e.get("attempt", 1) > 1 and e["status"] == "running" for e in events
        ),
        reused=sum(s["status"] == "reused" for s in stages),
        failed=sum(
            s["status"] in ("failed", "check_failed", "timeout") for s in stages
        ),
        verified=sum(a["status"] == "Verified" for a in attempts),
    )
    graph_review = review
    if decision and decision["action"] == "revise" and history:
        review = None
    if __package__:
        from .graph import review_graph
    else:
        from graph import review_graph
    if __package__:
        from .definitions import history as policies
    else:
        from definitions import history as policies
    summary["policies"] = policies(events)
    latest_plan = next(e for e in reversed(events) if e["status"] == "started")
    plan = latest_plan["forecast"]["steps"]
    summary["lastEvent"] = max(
        [events[-1]["time"]] + [e["time"] for e in latest + summary["decisions"]]
    )
    if sequential:
        plan = [
            dict(p, needs=p.get("needs", [plan[i - 1]["step"]] if i else []))
            for i, p in enumerate(plan)
        ]
    if (
        summary["remaining"] is not None
        and (
            latest_plan.get("parallel")
            or any(
                left.get("end", now) > right["start"] and left["name"] != right["name"]
                for left, right in zip(
                    attempts[-1]["stages"], attempts[-1]["stages"][1:]
                )
            )
        )
        and all("needs" in p for p in plan)
    ):
        from graphlib import TopologicalSorter

        costs = {
            r["name"]: 0
            if r["status"] in PASS
            else max(0, r["estimate"] - r["elapsed"])
            for r in summary["rows"]
        }
        deps = {p["step"]: p["needs"] for p in plan}
        finish_times = {}
        for step in TopologicalSorter(deps).static_order():
            finish_times[step] = costs[step] + max(
                (finish_times[d] for d in deps[step]), default=0
            )
        summary["remaining"] = round(max(finish_times.values(), default=0))
    if plan and summary["attempts"]:
        summary["graph"] = review_graph(summary, graph_review, plan)
    return summary, review


def messages(root):
    summary, review = task_summary(root)
    return surfaces(summary, review)


def surfaces(summary, review=None):
    result = []
    for surface, component, data in [
        ("run", "Run", summary),
        ("review", "Review", review),
    ]:
        for op, body in [
            ("createSurface", dict(catalogId=CATALOG)),
            (
                "updateComponents",
                dict(
                    components=[
                        dict(
                            id="root",
                            component=component,
                            payload={"@path": "/payload"},
                        )
                    ]
                ),
            ),
            ("updateDataModel", dict(path="/", value=dict(payload=json.dumps(data)))),
        ]:
            result.append({"version": "1.0", op: dict(surfaceId=surface, **body)})
    return result


if __package__:
    from .monitor import registry, collect
    from .pulse import Tracker
    from .feedback import submit, media, preview_path
else:
    from monitor import registry, collect
    from pulse import Tracker
    from feedback import submit, media, preview_path


class ConsoleServer(ThreadingHTTPServer):
    request_queue_size = 128

    def __init__(self, *args, **kwargs):
        self.cache = {}
        self.refresh = Lock()
        super().__init__(*args, **kwargs)

    def snapshot_bytes(self, selected, loader, generation=None):
        # Coalesce concurrent polls only. Submissions and previews always read live data.
        with self.refresh:
            entry = self.cache.get(selected)
            if not entry or (
                generation != entry[3]
                if generation is not None
                else time.monotonic() - entry[0] > 0.3
            ):
                raw = json.dumps(loader(), separators=(",", ":")).encode()
                entry = (
                    time.monotonic(),
                    raw,
                    gzip.compress(raw, compresslevel=1),
                    generation,
                )
                if len(self.cache) >= 24:
                    self.cache.clear()
                self.cache[selected] = entry
            return entry[1:3]


class Handler(BaseHTTPRequestHandler):
    def send(
        self, body, mime="application/json", status=200, span=None, compressed=False
    ):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        if self.path.startswith("/messages") and (HERE / "dist/app.js").exists():
            self.send_header(
                "X-Console-Build", str((HERE / "dist/app.js").stat().st_mtime_ns)
            )
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
        )
        if span:
            self.send_header("Content-Range", span)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.send_error(403)
        root = self.server.root
        if self.path in ("/live", "/review") and getattr(self.server, "monitor", None):
            return self.send((HERE / "index.html").read_bytes(), "text/html")
        tracker = getattr(self.server, "tracker", None)
        if tracker and self.path == "/pulse":
            return self.send(
                tracker.latest[2] if tracker.latest else {"healthy": False}
            )
        if self.path == "/favicon.ico":
            return self.send(b"", status=204)
        if getattr(self.server, "monitor", None) and self.path.startswith("/messages"):
            if __package__:
                from .monitor import portfolio
            else:
                from monitor import portfolio
            match = re.fullmatch(r"/messages(?:[?]task=([a-z0-9_-]+))?", self.path)
            if not match:
                return self.send_error(404)

            def load_board():
                board = (
                    tracker.board(match[1])
                    if tracker
                    else portfolio(self.server.monitor, match[1], task_summary)
                )
                return surfaces(dict(board.pop("detail") or {}, board=board))

            try:
                if isinstance(self.server, ConsoleServer):
                    raw, compressed = self.server.snapshot_bytes(
                        match[1],
                        load_board,
                        tracker.latest[2]["scans"]
                        if tracker and tracker.latest
                        else None,
                    )
                    if "gzip" in self.headers.get("Accept-Encoding", "").lower():
                        return self.send(compressed, compressed=True)
                    return self.send(raw)
                return self.send(load_board())
            except KeyError:
                return self.send_error(404)
        if self.path == "/messages":
            return self.send(messages(root))
        for url, file, mime in [
            ("/", "index.html", "text/html"),
            ("/app.js", "dist/app.js", "text/javascript"),
            ("/style.css", "style.css", "text/css"),
            ("/ui-review.css", "ui-review.css", "text/css"),
            ("/code-review.css", "code-review.css", "text/css"),
            ("/base.css", "node_modules/daisyui/daisyui.css", "text/css"),
        ]:
            if self.path == url:
                return self.send((HERE / file).read_bytes(), mime)
        if getattr(self.server, "monitor", None):
            match = re.fullmatch(r"/preview/([a-z0-9_-]+)/([a-f0-9]{64})", self.path)
            if match:
                spec = registry(self.server.monitor).get(match[1], {})
                path = preview_path(spec)
                if path and (media({"media": str(path)}) or {}).get("hash") == match[2]:
                    return self.preview(path)
            return self.send_error(404)
        if self.path.startswith(("/video/", "/cover/")):
            root, _ = family(root)
            _, review = snapshot(root)
            if review and self.path == "/cover/" + review["version"]:
                return self.send((root / "cover.jpg").read_bytes(), "image/jpeg")
            if review and self.path == "/video/" + review["version"]:
                body = (root / "final.mp4").read_bytes()
                if hashlib.sha256(body).hexdigest() != review["manifest"]["sha256"]:
                    return self.send_error(409)
                r = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
                if r:
                    a, b = int(r[1]), min(int(r[2] or len(body) - 1), len(body) - 1)
                    if a > b:
                        return self.send_error(416)
                    return self.send(
                        body[a : b + 1], "video/mp4", 206, f"bytes {a}-{b}/{len(body)}"
                    )
                return self.send(body, "video/mp4")
        self.send_error(404)

    def preview(self, path):
        with path.open("rb") as stream:
            size = stream.seek(0, 2)
            r = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            start = int(r[1]) if r else 0
            end = (
                min(size - 1, int(r[2] or size - 1), start + 4 * 1024 * 1024 - 1)
                if r
                else size - 1
            )
            if start > end:
                return self.send_error(416)
            self.send_response(206 if r else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(end - start + 1))
            if r:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            stream.seek(start)
            try:
                while stream.tell() <= end:
                    buf = stream.read(min(131072, end - stream.tell() + 1))
                    if not buf:
                        break
                    self.wfile.write(buf)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_POST(self):
        if getattr(self.server, "monitor", None) and self.path == "/feedback":
            if (
                self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get("Content-Type") != "application/json"
            ):
                return self.send_error(403)
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 48000:
                    raise ValueError()
                body = json.loads(self.rfile.read(n))
                spec = registry(self.server.monitor)[body["task"]]
                data, _ = task_summary(Path(spec["path"]))
                status = submit(
                    self.server.monitor, spec, body, data["attempts"][-1]["start"]
                )
                if getattr(self.server, "tracker", None):
                    self.server.tracker.scan()
                if isinstance(self.server, ConsoleServer):
                    with self.server.refresh:
                        self.server.cache.clear()
                return self.send({"status": status})
            except (ValueError, KeyError, TypeError, AttributeError, OSError):
                return self.send(
                    {"error": "Task or preview changed. Check the selected task."},
                    status=409,
                )
        if (
            getattr(self.server, "monitor", None)
            or self.path != "/decision"
            or self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.send_error(403)
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 8192:
                raise ValueError()
            self.send(
                decide(family(self.server.root)[0], json.loads(self.rfile.read(n)))
            )
        except (ValueError, KeyError, TypeError, AttributeError, BlockingIOError):
            self.send(
                {"error": "Decision invalid or review changed. Check the current cut."},
                status=409,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--monitor", type=Path, help="Read-only task registry")
    parser.add_argument("--port", type=int, default=4817)
    parser.add_argument("--decision", help="Explicit owner decision as JSON")
    parser.add_argument(
        "--revisions",
        action="store_true",
        help="Process revision requests locally with the configured agent and Modal",
    )
    args = parser.parse_args()
    if args.monitor and (args.revisions or args.decision):
        parser.error("Monitor mode cannot run workers or accept decisions")
    if args.decision:
        print(json.dumps(decide(family(args.root)[0], json.loads(args.decision))))
    else:
        server = ConsoleServer(("127.0.0.1", args.port), Handler)
        server.root = args.root
        server.monitor = args.monitor
        server.host = f"127.0.0.1:{args.port}"
        if args.revisions:
            from threading import Thread
            from revise import watch

            Thread(target=watch, args=(args.root.resolve(),), daemon=True).start()
        if args.monitor:
            server.tracker = Tracker(
                lambda: collect(args.monitor, task_summary),
                args.monitor.with_suffix(".events.jsonl"),
            )
            server.tracker.start()
        try:
            server.serve_forever()
        finally:
            if args.monitor:
                server.tracker.close()
