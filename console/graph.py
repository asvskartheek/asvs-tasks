"""Project execution records onto nested dependency graphs without dispatching work."""

import json
from graphlib import TopologicalSorter

PASS = {
    "passed",
    "reused",
    "rechecked",
    "approved",
    "verified",
    "completed",
    "published",
}
FAILED = {
    "failed",
    "timeout",
    "check_failed",
    "flagged",
    "interrupted",
    "rejected",
    "revise",
}


def node(key, label, needs=(), status=None, children=(), **fields):
    return dict(
        id=key,
        label=label,
        needs=list(needs),
        status=status,
        children=list(children),
        **fields,
    )


def resolve(nodes):
    """Validate and rank siblings. A parent succeeds only after every dependency."""
    by = {n["id"]: n for n in nodes}
    if len(by) != len(nodes):
        raise ValueError("Duplicate task")
    for n in nodes:
        if not set(n["needs"]) <= by.keys():
            raise ValueError("Unknown dependency")
    for key in TopologicalSorter({k: n["needs"] for k, n in by.items()}).static_order():
        n = by[key]
        parents = [by[x] for x in n["needs"]]
        n["rank"] = max((p["rank"] + 1 for p in parents), default=0)
        n["waitingOn"] = [p["id"] for p in parents if p["status"] not in PASS]
        children = n["children"]
        if children:
            resolve(children)
            if not n["status"]:
                statuses = [c["status"] for c in children]
                n["status"] = next(
                    (
                        s
                        for s in (
                            "failed",
                            "running",
                            "verifying",
                            "revise",
                            "rejected",
                            "waiting",
                        )
                        if s in statuses
                    ),
                    None,
                )
                if any(s in FAILED - {"revise", "rejected"} for s in statuses):
                    n["status"] = "failed"
                elif all(s in PASS for s in statuses):
                    n["status"] = "passed"
            for field, fn in (("start", min), ("end", max)):
                values = [c[field] for c in children if c.get(field) is not None]
                if values and (field == "start" or len(values) == len(children)):
                    n.setdefault(field, fn(values))
        if not n["status"]:
            n["status"] = "pending"
        if n["waitingOn"] and (n["status"] == "pending" or n["status"] in PASS):
            n["status"] = "waiting"
    return nodes


def review_graph(summary, review, plan):
    attempts = summary["attempts"]
    a = attempts[-1]
    history = summary["revisions"]
    # An owner revision may open a new job before it produces any new cut.
    history = [r for r in history if r.get("review", {}).get("time", 0) <= a["start"]]
    job = history[-1] if history else {}
    log = job.get("log", [])

    def step(name, label, needs):
        stages = [s for s in a["stages"] if s["name"] == name]
        last = stages[-1] if stages else {}
        source = last.get("source")
        records = stages
        if source:
            records = [
                s
                for s in attempts[source - 1]["stages"]
                if s["name"] == name and s.get("sha256") == last.get("sha256")
            ]
        checks = [r for s in records for r in s.get("observations", [])]
        return node(
            name,
            label,
            needs,
            last.get("status"),
            checks=checks,
            source=source,
            start=stages[0]["start"] if stages else None,
            end=last.get("end"),
            reason=last.get("reason"),
            evidence=last.get("evidence"),
            sha256=last.get("sha256"),
            retries=max(0, len(stages) - 1),
            estimate=next(
                (r["estimate"] for r in summary["rows"] if r["name"] == name), None
            ),
        )

    names = {
        "script": "Script",
        "voice": "Narration",
        "render": "Render",
        "visual-review": "Visual review",
    }
    production = [
        step(
            p["step"],
            names.get(p["step"], p["step"]),
            p.get(
                "needs",
                {"voice": ["script"], "render": ["script", "voice"]}.get(p["step"], []),
            ),
        )
        for p in plan
        if p["step"] != "visual-review"
    ]
    if not any(p["step"] == "visual-review" for p in plan):
        return resolve(production)
    visual = step("visual-review", "Visual review", [])
    voice = next((s for s in production if s["id"] == "voice"), {})
    audio = next(
        (
            e
            for e in reversed(log)
            if e["stage"] == "Audio review"
            and voice.get("sha256")
            and voice["sha256"] in e["detail"]
        ),
        None,
    )
    # A listening record is an observation, not permission to publish.
    if audio:
        voice["listening"] = audio["detail"]
    nodes = [node("create", "Create", children=production)]
    checks = [visual]
    if audio:
        checks.insert(
            0,
            node(
                "audio",
                "Listening review",
                status=audio["status"],
                evidence=audio["detail"],
                end=audio["time"],
            ),
        )

    needs = ["visual-review"]
    if history:
        result = job.get("comparison")
        calls = [
            c
            for c in job.get("usage", [])
            if c["name"] == "Opening comparison" and c["start"] >= a["start"]
        ]
        call = calls[-1] if calls else {}
        state = call.get("status")
        if result:
            state = "passed" if result["results"]["B"]["meets"] else "failed"
        elif state == "completed":
            state = "verifying"
        checks.append(
            node(
                "comparison",
                "Opening comparison",
                needs,
                state,
                checks=calls,
                start=call.get("start"),
                end=call["start"] + call["seconds"]
                if call.get("seconds") is not None
                else None,
                evidence=json.dumps(result["results"]) if result else None,
            )
        )
        needs = ["comparison"]
    prep = next(
        (
            e
            for e in reversed(log)
            if e["time"] >= a["start"] and "offline kit" in e["detail"]
        ),
        None,
    )
    ready = next(
        (
            e
            for e in reversed(log)
            if e["time"] >= a["start"]
            and e["stage"] == "Revise reel"
            and e["status"] == "passed"
        ),
        None,
    )
    kit_checks = [
        c
        for c in job.get("usage", [])
        if c.get("step") == "checkpoint" and c["start"] >= a["start"]
    ]
    kit_status = (
        "passed"
        if review
        else "failed"
        if prep and log[-1]["status"] == "failed"
        else "running"
        if prep
        else None
    )
    checks.append(
        node(
            "kit",
            "Platform previews",
            needs,
            kit_status,
            checks=kit_checks,
            start=prep and prep["time"],
            end=ready and ready["time"],
            sha256=review and review["manifest"]["sha256"],
        )
    )
    decision = review and review["decision"]
    owner_status = (
        {"reject": "rejected", "approve": "approved", "revise": "revise"}.get(
            decision["action"]
        )
        if decision
        else "waiting"
        if review
        else None
    )
    checks.append(
        node(
            "owner",
            "Owner review",
            ["kit", "audio"] if audio else ["kit"],
            owner_status,
            decision=decision,
            start=(ready or {}).get("time", a.get("end")) if review else None,
            end=decision and decision["time"],
        )
    )
    nodes.append(node("review", "Review", ["create"], children=checks))
    delivery = []
    for name, record in summary["delivery"].items():
        state = record["status"]
        delivery.append(
            node(
                name,
                name,
                children=[
                    node(
                        "post",
                        "Publish",
                        status="passed"
                        if state in ("published", "verified")
                        else "running"
                        if state == "sharing"
                        else None,
                    ),
                    node(
                        "verify",
                        "Verify link",
                        ["post"],
                        "verified" if state == "verified" else None,
                        evidence=record.get("url"),
                    ),
                ],
            )
        )
    nodes.append(node("publish", "Delivery", ["review"], children=delivery))
    history = summary["revisions"]
    if history:
        job = history[-1]
        log = job.get("log", [])
        activity_checks = [[] for _ in log]
        from bisect import bisect_right

        starts = [e["time"] for e in log]
        for check in job.get("usage", []):
            if (
                check.get("step") != "checkpoint"
                and check["name"] != "Opening comparison"
            ):
                index = bisect_right(starts, check["start"]) - 1
                if index >= 0:
                    activity_checks[index].append(check)
        actions = [
            node(
                str(i),
                e["stage"],
                status=e["status"]
                if e["status"] != "running" or i == len(log) - 1
                else "logged",
                evidence=e["detail"],
                checks=activity_checks[i],
                start=e["time"],
            )
            for i, e in enumerate(log)
        ]
        studies = [
            node(
                str(i),
                "Study " + str(i + 1),
                status="passed" if x["ready"] else "revise",
                start=x["start"],
                checks=x["checks"],
                evidence=x["evidence"],
            )
            for i, x in enumerate(job.get("previews", []))
        ]
        analyses = [
            node(
                str(x["last"]),
                f"Iterations {x['first']}–{x['last']}",
                status="passed" if x["review"] else "waiting",
                evidence=json.dumps(
                    x.get("review") or x.get("diagnosis") or x["causes"]
                ),
            )
            for x in summary["cycles"]
        ]
        improving = bool(
            log
            and log[-1]["stage"] == "Improve create-video"
            and log[-1]["status"] == "running"
        )
        nodes.append(
            node(
                "improve",
                "Improve",
                status="waiting"
                if any(not x["review"] for x in summary["cycles"])
                else "running"
                if improving
                else "recorded",
                start=log[-1]["time"] if improving else None,
                children=[
                    node("analysis", "Error analysis", children=analyses),
                    node(
                        "studies",
                        "Preview studies",
                        children=studies,
                        status="recorded" if studies else None,
                    ),
                    node(
                        "activity",
                        "Revision log",
                        children=actions,
                        status="recorded",
                    ),
                ],
            )
        )
        if log and log[-1]["status"] == "paused":
            nodes[-1]["status"] = "paused"
            nodes[-1]["children"].insert(
                0,
                node(
                    "diagnosis",
                    "Owner feedback",
                    status="paused",
                    decision=job["review"],
                    evidence=log[-1]["detail"],
                ),
            )
    return resolve(nodes)
