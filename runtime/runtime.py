"""Small trusted-package runner. Each attempt has a private workspace."""
import argparse
import fcntl
from datetime import datetime
from statistics import median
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

RUNNER = Path(__file__).resolve()
BASE = Path(os.environ.get("ASVS_TASK_DIR", RUNNER.parent)).resolve()
START = time.monotonic()
PROFILE = None
EXTRA = []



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
    global PROFILE, EXTRA
    if spec.get("profile"):
        require(re.fullmatch(r"[a-z][a-z0-9-]*",spec["profile"]), "invalid profile")
        PROFILE = Path(os.environ.get("ASVS_VIDEO_PROFILE") or
                       Path.home()/".config"/"asvs-tasks"/(spec["profile"]+".json")).resolve()
        if PROFILE.is_file():
            EXTRA.append(digest(PROFILE))
            if os.getenv("ASVS_D1_MODEL") or os.getenv("ASVS_D1_PYTHON"):
                EXTRA.append(canonical([os.getenv(k) for k in ("ASVS_D1_MODEL","ASVS_D1_PYTHON","ASVS_D1_THRESHOLDS")]))
    for helper in spec.get("helpers", []):
        require(re.fullmatch(r"[a-zA-Z0-9_-]+[.]py",helper), "invalid helper")
        EXTRA.append(digest(BASE / helper))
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
        attempts = step.get("attempts", spec["budget"]["attempts"])
        require(type(attempts) is int and attempts > 0, "invalid step attempts")
        estimate = step.get("estimate_s", step["timeout"])
        require(type(estimate) in (float, int) and 0 < estimate <= step["timeout"], "invalid estimate")
        seen.add(step["id"])
        names.add(step["output"])
    require(seen and all(type(spec["budget"][k]) is int and spec["budget"][k] > 0
                         for k in ("attempts", "seconds")), "invalid budget")
    return spec


def duration(value):
    """Integers mean seconds. No fractional frames or implicit rounding."""
    if type(value) is int:
        return value
    require(isinstance(value, str), "length must be seconds, 2min or m:ss")
    value = value.strip().lower()
    m = re.fullmatch(r"(\d+):([0-5]\d)", value)
    if m:
        return int(m[1])*60 + int(m[2])
    m = re.fullmatch(r"(\d+)\s*(?:m|min|mins|minutes?)(?:\s*([0-5]?\d)\s*(?:s|sec|seconds?))?", value)
    if m:
        return int(m[1])*60 + int(m[2] or 0)
    m = re.fullmatch(r"(\d+)\s*(?:s|sec|secs|seconds?)?", value)
    require(m, "length must be seconds, 2min or m:ss")
    return int(m[1])


def validate(fields, obj):
    require(isinstance(obj, dict) and obj.keys() == fields.keys(), f"expected exactly {list(fields)}")
    for key, rule in fields.items():
        value = obj[key]
        if rule["type"] == "duration":
            obj[key] = value = duration(value)
        else:
            require(type(value) is {"integer": int, "string": str}[rule["type"]], f"invalid type for {key}")
        if "min_chars" in rule:
            obj[key] = value = " ".join(value.split())
            require(rule["min_chars"] <= len(value) <= rule["max_chars"], f"invalid length for {key}")
        for bound in ["min", "max", "choices"]:
            if bound in rule:
                limit = rule[bound]
                ok = value in limit if bound == "choices" else value >= limit if bound == "min" else value <= limit
                require(ok, f"{key} violates {bound} {limit}")


def invoke(script, cwd, deadline, feedback=""):
    if time.monotonic() >= deadline:
        raise TimeoutError("deadline exceeded")
    with tempfile.TemporaryFile() as log:
        env = {"PATH": os.defpath, "HOME": str(cwd), "PYTHONUTF8": "1"}
        if PROFILE:
            env["ASVS_VIDEO_PROFILE"] = str(PROFILE)
        if PROFILE and PROFILE.is_file():
            env["ASVS_CHECK_LOG"] = str((cwd.parent / "checks.jsonl").resolve())
            env["ASVS_CHECK_STEP"] = script
            env["ASVS_LESSONS"]=os.environ.get("ASVS_LESSONS",str((cwd.parent/"lessons.jsonl").resolve()))
            for key in ("ASVS_D1_PYTHON", "ASVS_D1_MODEL", "ASVS_D1_THRESHOLDS"):
                if os.getenv(key):
                    env[key] = os.environ[key]
        if feedback:
            env["TASK_FEEDBACK"] = feedback
        proc = subprocess.Popen([sys.executable, "-I", str(BASE / script)], cwd=cwd,
                                stdout=log, stderr=log, start_new_session=True,
                                env=env)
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


def timestamp(epoch):
    return datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="milliseconds")


def signature(step, common, deps):
    return canonical([common, step["id"], step["output"], digest(BASE / step["worker"]),
                      [(p.name, digest(p)) for p in deps]])


def forecast(spec, obj, root, limit):
    state_path = root / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    common = [spec["version"], digest(RUNNER), digest(BASE / "requirements.txt"), obj, EXTRA]
    ready, steps = {}, []
    for step in spec["steps"]:
        key = step["id"]
        out = root / step["output"]
        prior = state.get(key, {})
        mode = "generate"
        if (all(n in ready for n in step["needs"]) and out.is_file() and not out.is_symlink()
                and prior.get("identity") == signature(step, common, [ready[n] for n in step["needs"]])
                and digest(out) == prior.get("sha256")):
            mode = "reuse" if prior.get("verifier") == digest(BASE / step["verify"]) else "recheck"
            ready[key] = out
        # Only pool observations with the same version, worker, verifier and execution mode.
        cohort = canonical([common[:3], EXTRA, key, digest(BASE / step["worker"]),
                            digest(BASE / step["verify"]), mode, obj.get("length", obj.get("seconds"))])
        path = BASE / ".timings" / ("times-" + cohort + ".jsonl")
        observed = []
        if path.exists():
            for line in path.read_text().splitlines()[-25:]:
                try:
                    value = float(line)
                    if 0 <= value < float("inf"):
                        observed.append(value)
                except ValueError:
                    continue
        fallback = 0.01 if mode == "reuse" else step.get("estimate_s", step["timeout"])
        steps.append(dict(step=key, needs=step["needs"], mode=mode, seconds=round(median(observed) if observed else fallback, 4),
                          samples=len(observed), basis="median" if observed else "initial", cohort=cohort))
    seconds = round(sum(x["seconds"] for x in steps), 4)
    start = time.time()
    elapsed = time.monotonic() - START
    return dict(seconds=seconds, expected_finish=timestamp(start + seconds),
                deadline=timestamp(start + limit - elapsed), at_risk=seconds + elapsed > limit, steps=steps)


def execute(spec, obj, root, limit, plan):
    deadline = START + limit
    state_path = root / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    outputs, events = {}, []
    common = [spec["version"], digest(RUNNER), digest(BASE / "requirements.txt"), obj, EXTRA]

    def trace(**event):
        with (root / "live.jsonl").open("a") as stream:
            stream.write(json.dumps(dict(event, time=time.time())) + "\n")

    trace(status="started", forecast=plan, request=obj)

    def emit(**event):
        trace(**event)
        events.append(event)
        with (root / "events.jsonl").open("a") as f:
            f.write(json.dumps(dict(event, time=time.time())) + "\n")

    def completed(index, before):
        row = plan["steps"][index]
        elapsed = time.monotonic() - before
        if row["mode"] == {"passed":"generate", "rechecked":"recheck", "reused":"reuse"}.get(events[-1]["status"]):
            (BASE / ".timings").mkdir(exist_ok=True)
            with (BASE / ".timings" / ("times-" + row["cohort"] + ".jsonl")).open("a") as f:
                f.write(f"{elapsed:.6f}\n")
        remaining = sum(item["seconds"] for item in plan["steps"][index+1:])
        print(json.dumps(dict(completed=row["step"], elapsed_s=round(elapsed,4),
                              expected_finish=timestamp(time.time()+remaining))), file=sys.stderr, flush=True)

    for index, step in enumerate(spec["steps"]):
        step_start = time.monotonic()
        key = step["id"]
        trace(step=key, status="running", attempt=1)
        deps = [outputs[n] for n in step["needs"]]
        out = root / step["output"]
        identity = signature(step, common, deps)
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
            completed(index, step_start)
            continue
        feedback = ""
        draft = None
        for attempt in range(1, step.get("attempts", spec["budget"]["attempts"])+1):
            before, usage = time.monotonic(), cpu()
            row = dict(step=key, attempt=attempt)
            if attempt > 1:
                trace(**row, status="running")
            try:
                with tempfile.TemporaryDirectory(dir=root) as folder:
                    work = Path(folder)
                    save(work / "input.json", obj)
                    for dep in deps:
                        shutil.copyfile(dep, work / dep.name)
                    inputs = [work / n for n in ["input.json"] + [p.name for p in deps]]
                    original = list(map(digest, inputs))
                    if draft is not None:
                        (work / "previous.json").write_bytes(draft)
                    invoke(step["worker"], work, step_deadline, feedback)
                    candidate = work / out.name
                    if not candidate.is_file() or candidate.is_symlink() or not candidate.stat().st_size:
                        raise RuntimeError("missing or empty output")
                    if original != list(map(digest, inputs)):
                        raise RuntimeError("worker changed inputs")
                    fingerprint = digest(candidate)
                    if step.get("revise_json") and candidate.stat().st_size <= 65536:
                        draft = candidate.read_bytes()
                    trace(**row, status="verifying")
                    evidence = invoke(step["verify"], work, step_deadline)
                    if digest(candidate) != fingerprint or time.monotonic() >= step_deadline:
                        raise RuntimeError("output changed or expired during verification")
                    candidate.replace(out)
                    state[key] = dict(identity=identity, verifier=verifier, sha256=fingerprint, evidence=evidence)
                    save(state_path, state)
                    outputs[key] = out
                    row.update(status="passed", evidence=evidence, sha256=fingerprint, bytes=out.stat().st_size)
            except (TimeoutError, RuntimeError) as e:
                feedback = str(e)[-800:]
                row.update(status="timeout" if isinstance(e, TimeoutError) else "failed", reason=str(e))
                failed_gate = re.search(r"exited [0-9]+: LOOPBACK\[(Code|D1|Agent)\]", feedback)
                if failed_gate:
                    gate = failed_gate[1]
                    row.update(loopback=gate, skipped={"Code":["D1","Agent","Human"],"D1":["Agent","Human"],"Agent":["Human"]}[gate])
            emit(**row, seconds=round(time.monotonic()-before, 4), child_cpu_s=round(cpu()-usage, 4))
            if key in outputs:
                break
            if row["status"] == "timeout" or "BLOCKED:" in feedback:
                break
        if key not in outputs:
            return dict(status="blocked", step=key, events=events)
        completed(index, step_start)
    return dict(status="passed", outputs={k: str(p) for k,p in outputs.items()}, events=events)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["onboard","estimate","run","analysis"])
    parser.add_argument("request", nargs="?")
    parser.add_argument("--seconds", type=int)
    parser.add_argument("--record", nargs=4, metavar=("WINDOW_ID","DIAGNOSIS","CHANGE","TEST"))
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
    require(args.request, "request YAML or JSON required")
    request = Path(args.request)
    obj = (yaml.safe_load if request.suffix.lower() in (".yaml", ".yml") else json.loads)(request.read_text())
    validate(spec["inputs"], obj)
    limit = spec["budget"]["seconds"]
    if args.seconds is not None:
        require(0 < args.seconds <= limit, "deadline must be positive and within budget")
        limit = args.seconds
    root = BASE / "runs" / canonical(obj)[:24]
    if args.action == "estimate":
        return dict(status="estimated", forecast=forecast(spec, obj, root, limit))
    root.mkdir(parents=True, exist_ok=True)
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if spec["id"]=="create-video":
            import runpy
            module=RUNNER.with_name("cycles.py")
            if not module.is_file():
                module=RUNNER.parent.parent/"console"/"cycles.py"
            gate=runpy.run_path(str(module))["admit"]
            report=gate(root,args.action,args.record)
            if report is not None:
                return report
        require(args.action=="run" and not args.record,"analysis only available for create-video")
        plan = forecast(spec, obj, root, limit)
        print(json.dumps(dict(forecast=plan)), file=sys.stderr, flush=True)
        forecast_start = time.monotonic()
        result = execute(spec, obj, root, limit, plan)
        with (root / "live.jsonl").open("a") as stream:
            stream.write(json.dumps(dict(status=result["status"], time=time.time())) + "\n")
        result.update(forecast=plan, finished_at=timestamp(time.time()),
                      forecast_error_s=round(time.monotonic()-forecast_start-plan["seconds"], 4))
        with (root / "timing.jsonl").open("a") as f:
            f.write(json.dumps({k:v for k,v in result.items() if k != "events" and k != "outputs"}) + "\n")
        return result


if __name__ == "__main__":
    try:
        result = main()
    except (ValueError, KeyError, TypeError, RuntimeError, OSError, yaml.YAMLError) as exc:
        result = dict(status="invalid", reason=str(exc))
    result["wall_s"] = round(time.monotonic()-START, 4)
    print(json.dumps(result))
    sys.exit({"analysis":0, "estimated":0, "passed":0, "ready":0, "invalid":2, "blocked":3}[result["status"]])
