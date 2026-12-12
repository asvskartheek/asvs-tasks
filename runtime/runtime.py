"""Small trusted-package runner. Each attempt has a private workspace."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import yaml

BASE = Path(__file__).resolve().parent
START = time.monotonic()


def digest(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for data in iter(lambda: f.read(65536), b""):
            h.update(data)
        return h.hexdigest()


def canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def save(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, indent=2, sort_keys=True))
    temp.replace(path)


def require(ok, why):
    if not ok:
        raise ValueError(why)


def load():
    spec = yaml.safe_load((BASE / "task.yaml").read_text())
    seen, names = set(), {"input.json", "state.json", "events.jsonl", "lock"}
    for step in spec["steps"]:
        require(re.fullmatch(r"[a-z][a-z0-9_-]*", step["id"]) and step["id"] not in seen, "duplicate or invalid step")
        require(set(step["needs"]) <= seen, "dependencies must precede their consumers")
        for field in ("worker", "verify", "output"):
            name = step[field]
            require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name), "invalid filename")
            if field != "output":
                require((BASE / name).is_file(), f"missing {name}")
        require(step["output"] not in names, "duplicate or reserved output")
        require(type(step["timeout"]) is int and step["timeout"] > 0, "invalid timeout")
        seen.add(step["id"])
        names.add(step["output"])
    require(seen and all(type(spec["budget"][k]) is int and spec["budget"][k] > 0
                         for k in ("attempts", "seconds")), "invalid budget")
    return spec


def validate(fields, obj):
    require(isinstance(obj, dict) and obj.keys() == fields.keys(), f"expected exactly {list(fields)}")
    for key, rule in fields.items():
        value = obj[key]
        require(type(value) is {"integer": int, "string": str}[rule["type"]], f"invalid type for {key}")
        for bound in ["min", "max", "choices"]:
            if bound in rule:
                limit = rule[bound]
                ok = value in limit if bound == "choices" else value >= limit if bound == "min" else value <= limit
                require(ok, f"{key} violates {bound} {limit}")


def invoke(script, cwd, deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError("deadline exceeded")
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen([sys.executable, "-I", str(BASE / script)], cwd=cwd,
                                stdout=log, stderr=log, start_new_session=True,
                                env={"PATH": os.defpath, "HOME": str(cwd), "PYTHONUTF8": "1"})
        try:
            proc.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise TimeoutError(f"{script} exceeded deadline")
        log.seek(max(0, log.tell()-800))
        note = log.read().decode(errors="replace").strip()
        if proc.returncode:
            raise RuntimeError(f"{script} exited {proc.returncode}: {note}")
        return note


def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def execute(spec, obj, root, limit):
    deadline = START + limit
    state_path = root / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    outputs, events = {}, []
    common = [spec["version"], digest(BASE / "runtime.py"), digest(BASE / "requirements.txt"), obj]

    def emit(**event):
        events.append(event)
        with (root / "events.jsonl").open("a") as f:
            f.write(json.dumps(dict(event, time=time.time())) + "\n")

    for step in spec["steps"]:
        key = step["id"]
        deps = [outputs[n] for n in step["needs"]]
        out = root / step["output"]
        identity = canonical([common, key, step["output"], digest(BASE / step["worker"]),
                              [(p.name, digest(p)) for p in deps]])
        verifier = digest(BASE / step["verify"])
        cached = state.get(key, {})
        step_deadline = min(deadline, time.monotonic() + step["timeout"])
        if time.monotonic() >= deadline:
            emit(step=key, status="timeout", reason="run deadline exceeded")
            return dict(status="blocked", step=key, events=events)
        if (cached.get("identity") == identity and out.is_file() and not out.is_symlink()
                and digest(out) == cached["sha256"]):
            if cached.get("verifier") == verifier:
                emit(step=key, status="reused", sha256=cached["sha256"])
            else:
                before, usage = time.monotonic(), cpu()
                try:
                    with tempfile.TemporaryDirectory(dir=root) as folder:
                        work = Path(folder)
                        save(work / "input.json", obj)
                        for artifact in deps + [out]:
                            shutil.copyfile(artifact, work / artifact.name)
                        note = invoke(step["verify"], work, step_deadline)
                        if digest(work / out.name) != cached["sha256"]:
                            raise RuntimeError("verifier changed the output")
                except (TimeoutError, RuntimeError) as e:
                    emit(step=key, status="check_failed", reason=str(e), seconds=time.monotonic()-before)
                    return dict(status="blocked", step=key, events=events)
                cached.update(verifier=verifier, evidence=note)
                save(state_path, state)
                emit(step=key, status="rechecked", evidence=note, sha256=cached["sha256"],
                     seconds=time.monotonic()-before, child_cpu_s=cpu()-usage)
            outputs[key] = out
            continue
        for attempt in range(1, spec["budget"]["attempts"]+1):
            before, usage = time.monotonic(), cpu()
            row = dict(step=key, attempt=attempt)
            try:
                with tempfile.TemporaryDirectory(dir=root) as folder:
                    work = Path(folder)
                    save(work / "input.json", obj)
                    for dep in deps:
                        shutil.copyfile(dep, work / dep.name)
                    inputs = [work / n for n in ["input.json"] + [p.name for p in deps]]
                    original = list(map(digest, inputs))
                    invoke(step["worker"], work, step_deadline)
                    candidate = work / out.name
                    if not candidate.is_file() or candidate.is_symlink() or not candidate.stat().st_size:
                        raise RuntimeError("missing or empty output")
                    if original != list(map(digest, inputs)):
                        raise RuntimeError("worker changed inputs")
                    fingerprint = digest(candidate)
                    evidence = invoke(step["verify"], work, step_deadline)
                    if digest(candidate) != fingerprint or time.monotonic() >= step_deadline:
                        raise RuntimeError("output changed or expired during verification")
                    candidate.replace(out)
                    state[key] = dict(identity=identity, verifier=verifier, sha256=fingerprint, evidence=evidence)
                    save(state_path, state)
                    outputs[key] = out
                    row.update(status="passed", evidence=evidence, sha256=fingerprint, bytes=out.stat().st_size)
            except (TimeoutError, RuntimeError) as e:
                row.update(status="timeout" if isinstance(e, TimeoutError) else "failed", reason=str(e))
            emit(**row, seconds=round(time.monotonic()-before, 4), child_cpu_s=round(cpu()-usage, 4))
            if key in outputs:
                break
            if row["status"] == "timeout":
                break
        if key not in outputs:
            return dict(status="blocked", step=key, events=events)
    return dict(status="passed", outputs={k: str(p) for k,p in outputs.items()}, events=events)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["onboard","run"])
    parser.add_argument("request", nargs="?")
    parser.add_argument("--seconds", type=int)
    args = parser.parse_args()
    spec = load()
    if args.action == "onboard":
        validate(spec["inputs"], json.loads((BASE / "example.json").read_text()))
        if spec.get("probe"):
            require(re.fullmatch(r"[a-zA-Z0-9_-]+[.]py", spec["probe"]), "invalid probe")
            with tempfile.TemporaryDirectory() as folder:
                evidence = invoke(spec["probe"], Path(folder), time.monotonic()+10)
        else:
            evidence = None
        return dict(status="ready", contract=spec, probe=evidence)
    require(args.request, "request JSON required")
    obj = json.loads(Path(args.request).read_text())
    validate(spec["inputs"], obj)
    limit = spec["budget"]["seconds"]
    if args.seconds is not None:
        require(0 < args.seconds <= limit, "deadline must be positive and within budget")
        limit = args.seconds
    root = BASE / "runs" / canonical(obj)[:24]
    root.mkdir(parents=True, exist_ok=True)
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return execute(spec, obj, root, limit)


if __name__ == "__main__":
    try:
        result = main()
    except (ValueError, KeyError, TypeError, RuntimeError, OSError, yaml.YAMLError) as exc:
        result = dict(status="invalid", reason=str(exc))
    result["wall_s"] = round(time.monotonic()-START, 4)
    print(json.dumps(result))
    sys.exit({"passed":0, "ready":0, "invalid":2, "blocked":3}[result["status"]])
