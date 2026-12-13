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


def pair_check(story):
    if "pairs" not in story:
        return
    with observe("Do the same weights reach the scale?") as row:
        left, right = story["pairs"]
        row["evidence"] = f"Close-up {left} · first weighing {right}"
        if left != right or left[0] != 2 * left[1] or left[1] <= 0:
            raise SystemExit("The stones change between the close-up and the weighing")


def prior_checks(story):
    enforce("opening", opening(story))
    enforce("draft", key(story))
    pair_check(story)
    sale_check(story)
    reveal_check(story)


def derive(source, reason):
    # Untrusted notes can select a detector, never executable logic or a threshold.
    for words, identifier, question in [
        (
            r"hook|opening|curiosity",
            "loss",
            "Does the opening explicitly describe a loss or disappearance?",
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


def sale_check(story):
    if "sale" not in story:
        return
    with observe("Does the same bead count survive the sale?") as row:
        contract = story["sale"]
        counted = contract["rows"] * contract["per_row"]
        row["evidence"] = (
            f"{counted} on the pan + {contract['missing']} missing vs {sum(contract['weights'])} on the scale"
        )
        if (
            counted + contract["missing"] != sum(contract["weights"])
            or counted != sum(contract["weights"][:-1])
            or counted != contract["opening"]
        ):
            raise SystemExit("The bead count changes between the opening and payoff")


def reveal_check(story):
    """Guard the directed thirteen-unit puzzle against known verbal spoilers."""
    if story.get("sale", {}).get("weights") != [8, 4, 1]:
        return
    with observe("Is the missing weight kept secret until the answer?") as row:
        for i, scene in enumerate(story["scenes"][10:13], 10):
            words = " ".join(re.findall(r"\w+", scene["line"].casefold()))
            if re.search(
                r"\b(?:(?:set|leave|omit|skip|exclude|ignore|discard|remove|drop|avoid|put) (?:out )?(?:the )?(?:two|2)|(?:four|4) (?:and|plus|with) (?:one|1)|(?:one|1) (?:and|plus|with) (?:four|4))\b",
                words,
            ):
                row["evidence"] = f"Shot {i} names the solution before shot 13"
                raise SystemExit(row["evidence"])
        row["evidence"] = "No known verbal spoiler in shots 10–12"
