"""Local regression checks. Review text is data and never becomes executable code."""

from pathlib import Path
import hashlib, json, os, re, time
from observations import observe


def key(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def opening(story):
    return " ".join(re.findall(r"\w+", story["scenes"][0]["line"].casefold()))


def records():
    path = os.getenv("ASVS_LESSONS")
    if not path or not Path(path).exists():
        return []
    rows = {}
    for line in Path(path).read_text().splitlines(True):
        if line.endswith("\n"):
            row = json.loads(line)
            rows[row["id"]] = row
    return list(rows.values())


def remember(source, kind, target, reason, **extra):
    path = os.getenv("ASVS_LESSONS")
    if not path:
        return
    record = dict(
        id=key([kind, target]),
        time=time.time(),
        source=source,
        kind=kind,
        target=target,
        reason=str(reason)[:380],
        **extra,
    )
    if any(r["id"] == record["id"] for r in records()):
        return
    with Path(path).open("a") as f:
        f.write(json.dumps(record) + "\n")


def owner_feedback(story, decision):
    if decision["action"] not in ("revise", "reject"):
        return
    reason = decision["note"]
    derive("Human", reason)
    remember("Human", "cut", decision["sha256"], reason)
    if re.search(r"\b(hook|opening|intro|first line)\b", reason, re.I):
        remember("Human", "opening", opening(story), reason)
    if re.search(r"\b(mix|soundtrack|music)\b", reason, re.I):
        remember("Human", "mix", "missing", reason)


def enforce(kind, value):
    rules = [r for r in records() if r["kind"] == kind]
    if not rules:
        return
    names = {
        "opening": "Has the rejected opening been rewritten?",
        "draft": "Has the rejected story changed?",
        "cut": "Has the rejected cut changed?",
        "mix": "Is a measured music mix present?",
        "frames": "Have the rejected visuals changed?",
    }
    with observe(names[kind], rules=[r["id"] for r in rules]) as row:
        for r in rules:
            if r["target"] == value:
                row["match"] = r["id"]
                row["evidence"] = r["reason"]
                raise SystemExit(
                    "Correct the previously rejected " + kind + ": " + r["reason"]
                )


def prior_checks(story):
    enforce("opening", opening(story))
    enforce("draft", key(story))
    from contracts import for_story
    contract = for_story(story)
    if contract:
        contract.preflight(story)


def derive(source, reason):
    # Untrusted notes can select a detector, never executable logic or a threshold.
    for words, identifier, question in [
        (
            r"hook|opening|curiosity",
            "open_question",
            "Does the opening leave a specific question unresolved?",
        ),
        (
            r"continuity|payoff|ending",
            "return",
            "Does the ending return to the same situation as the opening?",
        ),
        (
            r"generic|boring",
            "specific",
            "Does the first line identify a specific object rather than just introducing a topic?",
        ),
    ]:
        if re.search(words, reason, re.I):
            remember(source, "probe", identifier, reason, question=question)
