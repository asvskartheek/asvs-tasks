"""Local check journal. Never serialize provider prompts, raw replies or configuration."""

import contextlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time
import uuid


def cascade(code, d1, agent):
    """Each invocation is one candidate. An exception immediately unwinds to its worker."""
    stage = "Code"
    try:
        candidate = code()
        stage = "D1"
        d1(candidate)
        stage = "Agent"
        return agent(candidate)
    except (Exception, SystemExit) as error:
        # The runner uses the marker for feedback and bounded retries. Never
        # continue a partially checked candidate, including on provider failure.
        raise SystemExit(f"LOOPBACK[{stage}] {str(error)[:660]}") from None


def usage():
    own = resource.getrusage(resource.RUSAGE_SELF)
    child = resource.getrusage(resource.RUSAGE_CHILDREN)
    return (
        own.ru_utime + own.ru_stime + child.ru_utime + child.ru_stime,
        own.ru_maxrss / (1048576 if sys.platform == "darwin" else 1024),
    )


@contextlib.contextmanager
def observe(name, method="Code", **data):
    journal = os.getenv("ASVS_CHECK_LOG")
    if not journal:
        yield data
        return
    row = dict(
        name=name,
        method=method,
        id=uuid.uuid4().hex,
        start=time.time(),
        step=os.getenv("ASVS_CHECK_STEP"),
        **data,
    )

    def emit():
        with open(journal, "a") as f:
            f.write(json.dumps(row) + "\n")

    row["status"] = "running"
    emit()
    before, _ = usage()
    start = time.perf_counter()
    try:
        yield row
        if row["status"] == "running":
            row["status"] = "passed"
    except BaseException as exc:
        if isinstance(exc, SystemExit) and "Unapproved pronunciation" in str(exc):
            row["evidence"] = "No approved pronunciation record in the active profile."

        row["status"] = "failed"
        raise
    finally:
        elapsed = time.perf_counter() - start
        cpu, rss = usage()
        row.update(seconds=elapsed, cpu=max(0, cpu - before), peak_mb=rss)
        emit()


def account(row, reply):
    """Use only reported usage. Cache reads and writes have different rates."""
    if not isinstance(reply, dict):
        return
    models = reply.get("modelUsage")
    if isinstance(models, dict):
        row["models"] = [k for k in models if isinstance(k, str) and len(k) < 100]
    elif isinstance(reply.get("model"), str):
        row["models"] = [reply["model"]]
    stats = reply.get("usage") or {}
    for key in (
        "input_tokens",
        "output_tokens",
        "cache_read_input_tokens",
        "cache_creation_input_tokens",
    ):
        if isinstance(stats, dict) and type(stats.get(key)) is int:
            row[key] = stats[key]
    if type(reply.get("total_cost_usd")) in (int, float):
        row["usd"] = reply["total_cost_usd"]


# None records a signal only. Positive traits require a minimum probability.
QUESTIONS = {
    "greeting": ("Does the opening include a greeting?", None),
    "subscribe": ("Does the opening ask viewers to subscribe or like the video?", 0.95),
    "quantity": ("Does the opening mention a number or quantity?", None),
    "follow": ("Does the ending ask viewers to follow a social media account?", 0.95),
    "unfinished": (
        "Does the ending promise to reveal the answer in another video?",
        None,
    ),
    "curiosity": (
        "Does the opening raise a concrete question that makes the viewer curious?",
        None,
    ),
    "stakes": ("Does the opening describe something that someone could lose?", None),
    "payoff": ("Does the ending resolve the opening question?", None),
}
VISUAL = {
    "focus": ("Is there a single clear focal point?", None),
    "clutter": ("Is the image cluttered with distracting objects?", None),
    "tension": ("Can you see a problem or imbalance without reading the text?", None),
    "obstruction": ("Does text cover the main subject?", None),
}


def screen(story, frame=False):
    python = os.getenv("ASVS_D1_PYTHON")
    if not python and not os.getenv("ASVS_D1_MODEL"):
        return
    if not python or not os.getenv("ASVS_D1_MODEL"):
        raise SystemExit("BLOCKED: Incomplete local D1 configuration")
    try:
        result = subprocess.run(
            [
                python,
                "-I",
                str(Path(__file__).resolve()),
                "frame" if frame else "screen",
            ],
            input=json.dumps(story),
            text=True,
            capture_output=True,
            env=dict(os.environ, HF_HUB_OFFLINE="1"),
            timeout=45,
        )
    except (OSError, subprocess.SubprocessError):
        raise SystemExit("BLOCKED: Local D1 screening unavailable")
    if result.returncode == 3:
        raise SystemExit(
            "D1 requested revision: " + result.stdout.strip().splitlines()[-1][:350]
        )
    if result.returncode:
        raise SystemExit("BLOCKED: Local D1 screening failed")


MINIMUM = {"quantity", "curiosity", "stakes", "payoff", "focus", "tension"}


def evaluate_batch(predict, model, processor, path, state, frame=None):
    from lessons import records

    group = dict(VISUAL if frame else QUESTIONS)
    if not frame:
        for rule in records():
            if rule["kind"] == "probe":
                group["learned_" + rule["target"]] = (rule["question"], None)
    custom = json.loads(os.getenv("ASVS_D1_THRESHOLDS", "{}"))
    if not isinstance(custom, dict) or set(custom) - set(QUESTIONS | VISUAL):
        raise ValueError("Unknown D1 threshold")
    specs = {k: dict(type="bool", instructions=q) for k, (q, _) in group.items()}
    flags = []
    with observe(
        "Opening frame" if frame else "Opening and ending",
        "D1",
        model=path.name,
        sample=state,
    ) as row:
        answers = predict(
            model, processor, state, specs, **({"images": [frame]} if frame else {})
        )["answers"]
        row["questions"] = []
        for key, (question, default) in group.items():
            probability = answers[key]["probability"]
            threshold = custom.get(key, default)
            for value in [probability] + ([] if threshold is None else [threshold]):
                if type(value) not in (int, float) or not 0 <= value <= 1:
                    raise ValueError("Invalid D1 probability or threshold")
            minimum = key in MINIMUM or key.startswith("learned_")
            flag = threshold is not None and (
                probability < threshold if minimum else probability >= threshold
            )
            if flag:
                flags.append(question)
            row["questions"].append(
                dict(
                    key=key,
                    question=question,
                    probability=probability,
                    threshold=threshold,
                    minimum=minimum,
                    status=("flagged" if flag else "passed")
                    if threshold is not None
                    else "measured",
                )
            )
        row["status"] = "flagged" if flags else "completed"
    return flags


def local(data, frame=False):
    path = Path(os.environ["ASVS_D1_MODEL"])
    with observe("Model startup", "D1", model=path.name, setup=True):
        from mlx_vlm import load
        from mlx_vlm.decision import predict

        model, processor = load(str(path))
    if frame:
        import base64, tempfile

        with tempfile.NamedTemporaryFile(suffix=".jpg") as image:
            image.write(base64.b64decode(data, validate=True))
            image.flush()
            return evaluate_batch(predict, model, processor, path, None, image.name)
    scenes = data["scenes"]
    state = "Opening: " + scenes[0]["line"] + "\nEnding: " + scenes[-1]["line"]
    return evaluate_batch(predict, model, processor, path, state)


if __name__ == "__main__" and sys.argv[1:] in (["screen"], ["frame"]):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    flags = local(json.load(sys.stdin), sys.argv[1] == "frame")
    if flags:
        print(" ".join(flags))
        sys.exit(3)
