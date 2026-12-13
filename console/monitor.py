"""Read-only portfolio of explicitly registered run directories."""

import json
import re
from pathlib import Path


def registry(file):
    data = json.loads(Path(file).read_text())
    if not data or any(not re.fullmatch(r"[a-z0-9_-]{1,64}", k) for k in data):
        raise ValueError("Expected named task directories")
    return data


if __package__:
    from .activity import activity
    from .feedback import feedback
else:
    from activity import activity
    from feedback import feedback


def collect(file, summarize):
    tasks = registry(file)
    cards = []
    details = dict.fromkeys(tasks)
    for key, spec in tasks.items():
        card = dict(id=key, label=spec.get("label", key))
        cards.append(card)
        try:
            root = Path(spec["path"])
            data, _ = summarize(root, sequential=spec.get("sequential", False))
            task = data["task"]
            card["taskType"] = spec.get("task") or (
                (data["policies"][-1]["policy"] or {}).get("base") or {}
            ).get("task")
            active = [
                r["name"]
                for r in data["rows"]
                if r["status"] in ("running", "verifying")
            ]
            try:
                session = activity(spec)
            except (OSError, ValueError, KeyError):
                session = {"unavailable": True}
            data["session"] = session
            if session.get("start", 0) > data["lastEvent"] and not active:
                task["recordedState"] = task["state"]
                task["state"] = (
                    "Session active" if session.get("active") else "Session ended"
                )
                task["elapsed"] = (
                    data["now"] if session.get("active") else session["end"]
                ) - task["started"]
            feedback(file, spec, data)
            if session.get("updates"):
                data["lastEvent"] = max(
                    data["lastEvent"], session["updates"][-1]["time"]
                )
            if data.get("inbox", {}).get("notes"):
                data["lastEvent"] = max(
                    data["lastEvent"], data["inbox"]["notes"][0]["time"]
                )
            card.update(
                session={k: session.get(k) for k in ("start", "end", "active")}
                if task.get("recordedState")
                else None,
                openFindings=task.get("openFindings", 0),
                state=task["state"],
                stage=active,
                elapsed=task["elapsed"],
                remaining=data["remaining"],
                iteration=task["iterations"],
                now=data["now"],
                updated=data["lastEvent"],
                passed=sum(
                    r["status"] in ("passed", "reused", "rechecked")
                    for r in data["rows"]
                ),
                total=len(data["rows"]),
                phases=[r["status"] for r in data["rows"]],
            )
            data["taskType"] = spec.get("task")
            data["instanceKey"] = key
            details[key] = data
        except (OSError, ValueError, IndexError, KeyError, TypeError, StopIteration):
            card["state"] = "Feed unavailable"
    return cards, details


def portfolio(file, selected, summarize):
    cards, details = collect(file, summarize)
    selected = selected or cards[0]["id"]
    return dict(detail=details[selected], selected=selected, cards=cards)
