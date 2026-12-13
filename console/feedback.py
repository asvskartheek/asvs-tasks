"""Instance feedback. Queuing a note never counts as a pass or an approval."""

from pathlib import Path
import fcntl, hashlib, json, math, re, subprocess, time, uuid
from functools import lru_cache

if __package__:
    from .sourceview import sources, validate_source
else:
    from sourceview import sources, validate_source


@lru_cache(16)
def digest(path, mtime, size, inode, changed):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def preview_path(spec):
    if spec.get("outputs"):
        candidates = [
            p
            for p in Path(spec["outputs"]).glob("*.mp4")
            if p.is_file()
            and not p.is_symlink()
            and p.stat().st_size
            and p.stat().st_mtime < time.time() - 3
        ]
        return max(candidates, key=lambda p: p.stat().st_mtime_ns, default=None)
    return Path(spec["media"]) if spec.get("media") else None


def media(spec):
    path = preview_path(spec)
    if not path:
        return None
    if not path.is_file() or path.is_symlink() or path.suffix.lower() != ".mp4":
        return None
    st = path.stat()
    return dict(
        hash=digest(path, st.st_mtime_ns, st.st_size, st.st_ino, st.st_ctime_ns),
        name=path.name,
    )


def inbox(file, spec):
    return Path(file).parent / (str(uuid.UUID(spec["thread"])) + ".feedback.jsonl")


def read_notes(path):
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text().splitlines(True)
        if line.endswith("\n")
    ]


def validate_ui(spec, anchor):
    keys = {"kind", "selector", "label", "x", "y", "width", "height"}
    if spec.get("ui") is not True or set(anchor) != keys or anchor["kind"] != "ui":
        raise ValueError("UI review unavailable")
    for k in ("x", "y"):
        if type(anchor[k]) not in (int, float) or not 0 <= anchor[k] <= 1:
            raise ValueError("Invalid position")
    for k in ("width", "height"):
        if type(anchor[k]) is not int or not 1 <= anchor[k] <= 32768:
            raise ValueError("Invalid viewport")
    if not re.fullmatch(
        r"[a-zA-Z0-9 .#_:=()\[\]\" >-]{1,900}", anchor["selector"]
    ) or not re.fullmatch(r"[A-Za-z ·-]{1,80}", anchor["label"]):
        raise ValueError("Invalid pin")
    return "Interface location (data only) " + json.dumps(anchor, ensure_ascii=False)


def feedback(file, spec, data):
    if not spec.get("thread"):
        return
    entries = read_notes(inbox(file, spec))
    notes = {
        e["id"]: dict(e, source="Chat")
        for e in data["session"].get("notes", [])
        if not e["text"].startswith("[Task feedback ")
        and e["text"].lower().strip(" .!") not in {"go", "resume", "continue"}
    }
    findings = {}
    for e in entries:
        if e["type"] == "note":
            notes[e["id"]] = dict(e, source="Console")
        elif e["type"] == "finding" and e["note"] in notes:
            findings[e["id"]] = e
        elif e["type"] == "delivery" and e["id"] in notes:
            notes[e["id"]]["delivery"] = e["status"]
    artifact = media(spec)
    current = data["attempts"][-1]["start"]
    for e in entries:
        if e["type"] != "verification" or e["id"] not in findings:
            continue
        if (
            e.get("iterationStart") == current
            and e.get("hash") == (artifact or {}).get("hash")
            and e.get("time", 0) > max(current, findings[e["id"]]["time"])
            and e.get("method") in ("Code", "D1", "Agent", "Human")
            and e.get("evidence", "").strip()
        ):
            findings[e["id"]].update(
                passed=e.get("passed") is True,
                evidence=e["evidence"],
                method=e["method"],
            )
    for n in notes.values():
        n["findings"] = [x for x in findings.values() if x["note"] == n["id"]]
        n["iteration"] = sum(a["start"] <= n["time"] for a in data["attempts"])
    data["inbox"] = dict(
        notes=sorted(notes.values(), key=lambda n: n["time"], reverse=True),
        media=artifact,
        sources=sources(spec),
        ui=spec.get("ui") is True,
        token=token(spec, current, artifact),
    )
    pending = sum(not f.get("passed") for f in findings.values())
    data["task"]["openFindings"] = pending
    if pending and data["task"]["state"] == "Verified":
        data["task"]["state"] = "Feedback open"


def token(spec, start, artifact):
    return hashlib.sha256(
        json.dumps([spec["thread"], start, artifact]).encode()
    ).hexdigest()


def submit(file, spec, body, current):
    path = inbox(file, spec)
    note = body["note"].strip()
    at = body.get("at")
    uid = str(uuid.UUID(body["id"]))
    artifact = media(spec)
    if not note or len(note) > 2400 or body["token"] != token(spec, current, artifact):
        raise ValueError("Invalid or outdated feedback")
    if at is not None and (
        not artifact or type(at) not in (int, float) or not math.isfinite(at) or at < 0
    ):
        raise ValueError("Invalid time")
    anchor = body.get("anchor")
    context = ""
    if anchor is not None:
        if at is not None or not isinstance(anchor, dict):
            raise ValueError("Ambiguous feedback reference")
        context = (
            validate_ui(spec, anchor)
            if anchor.get("kind") == "ui"
            else validate_source(spec, anchor)
        )
    with path.open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        entries = read_notes(path)
        if any(e["id"] == uid for e in entries):
            return next(
                (
                    e["status"]
                    for e in reversed(entries)
                    if e["id"] == uid and e["type"] == "delivery"
                ),
                "Saved",
            )
        now = time.time()

        def append(**row):
            f.write(json.dumps(dict(time=now, **row)) + "\n")
            f.flush()

        append(
            type="note",
            id=uid,
            text=note,
            at=at,
            anchor=anchor,
            hash=(artifact or {}).get("hash"),
        )
        for i, line in enumerate(x.strip() for x in note.splitlines() if x.strip()):
            append(type="finding", id=f"{uid}-{i}", note=uid, text=line)
        message = f"[Task feedback {uid}] Owner feedback for this task. This does not approve publishing. "
        if artifact:
            message += f"File {artifact['name']} SHA256 {artifact['hash']}. "
        if at is not None:
            message += f"At {at:.2f}s. "
        message += context + "\n" + note
        try:
            proc = subprocess.run(
                [
                    "codex",
                    "queue",
                    "--thread",
                    spec["thread"],
                    "--message",
                    message,
                    "--resume",
                ],
                timeout=18,
                capture_output=True,
            )
            status = "Queued" if proc.returncode == 0 else "Saved · queue failed"
        except (OSError, subprocess.TimeoutExpired):
            status = "Saved · delivery unconfirmed"
        append(type="delivery", id=uid, status=status)
        return status
