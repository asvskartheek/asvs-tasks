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


def screen(story):
    python = os.getenv("ASVS_D1_PYTHON")
    if not python or not os.getenv("ASVS_CHECK_LOG"):
        return
    try:
        subprocess.run(
            [python, "-I", str(Path(__file__).resolve()), "screen"],
            input=json.dumps(story),
            text=True,
            capture_output=True,
            env=dict(os.environ, HF_HUB_OFFLINE="1"),
            timeout=45,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        with observe("Local screening unavailable", "D1") as row:
            row["status"] = "unavailable"


def local(story):
    path = Path(os.environ["ASVS_D1_MODEL"])
    with observe("Model startup", "D1", model=path.name, setup=True):
        from mlx_vlm import load
        from mlx_vlm.decision import predict

        model, processor = load(str(path))
    opening = story["scenes"][0]["line"]
    closing = story["scenes"][-1]["line"]
    for name, text, prompt in [
        ("Intro greeting", opening, "Does the text include a greeting?"),
        (
            "Channel promotion",
            opening,
            "Is the viewer asked to subscribe or like the video?",
        ),
        ("Opening quantity", opening, "Does the text contain a number or a quantity?"),
        (
            "Closing promotion",
            closing,
            "Does this sentence ask viewers to follow a social media account?",
        ),
        (
            "Unfinished ending",
            closing,
            "Does this text promise to reveal the answer in another video?",
        ),
    ]:
        with observe(name, "D1", model=path.name, question=prompt, sample=text) as row:
            answer = predict(
                model,
                processor,
                text,
                {"check": {"type": "bool", "instructions": prompt}},
            )["answers"]["check"]
            row.update(
                status="yes" if answer["value"] else "no",
                probability=answer["probability"],
            )


if __name__ == "__main__" and sys.argv[1:] == ["screen"]:
    local(json.load(sys.stdin))
