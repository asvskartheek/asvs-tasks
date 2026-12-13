"""Pin task policies to iterations. No code from the plan is executed."""

import hashlib
import json
import math
import uuid


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def checks(policy):
    return policy["base"]["checks"] + policy["local"]


def pin(plan, events):
    steps = plan["steps"]
    rules = plan.get("checks", [])
    local = plan.get("local", [])
    name = plan.get("task", "").strip()
    stages = {s["step"] for s in steps}
    if not name or {r["step"] for r in rules} != stages:
        raise ValueError("Declare a task and a check for every step")
    base = {
        "task": name,
        "steps": [{"step": s["step"], "needs": s["needs"]} for s in steps],
        "checks": rules,
    }
    policy = dict(
        base=base,
        local=local,
        version=fingerprint(base),
        reason=plan.get("reason", "").strip(),
    )
    seen = set()
    for r in checks(policy):
        if (
            r["step"] not in stages
            or r["id"] in seen
            or not all(r[k].strip() for k in ("id", "question", "metric"))
            or r["op"] not in ("min", "max")
            or type(r["value"]) not in (float, int)
            or not math.isfinite(r["value"])
        ):
            raise ValueError("Invalid or duplicate verification rule")
        seen.add(r["id"])
    prior = next(
        (e.get("policy") for e in reversed(events) if e["status"] == "started"), None
    )
    policy["instance"] = prior["instance"] if prior else uuid.uuid4().hex
    if prior and prior["base"]["task"] != name:
        raise ValueError("Cannot change the task of an existing instance")
    if (
        prior
        and (base != prior["base"] or local != prior["local"])
        and not policy["reason"]
    ):
        raise ValueError("Explain the definition change")
    if events and events[-1]["status"] == "blocked":
        failed = next(e for e in reversed(events) if e.get("status") == "failed")
        old = checks(prior) if prior else []
        added = [
            r for r in checks(policy) if r["step"] == failed["step"] and r not in old
        ]
        if (
            not policy["reason"]
            or not added
            or any(r not in checks(policy) for r in old)
        ):
            raise ValueError(
                "Retry requires a diagnosis and an additional check on the failed step"
            )
        policy["finding"] = failed["reason"]
    return policy


def validate(policy, step, observed):
    rules = [r for r in checks(policy) if r["step"] == step]
    if not isinstance(observed, dict) or set(observed) != {r["id"] for r in rules}:
        raise ValueError("Supply a measurement for every declared check")
    failures = []
    for r in rules:
        v = observed[r["id"]]
        if type(v) not in (float, int) or not math.isfinite(v):
            raise ValueError("Expected finite numeric measurements")
        if v < r["value"] if r["op"] == "min" else v > r["value"]:
            failures.append(r["id"])
    return failures


def history(events):
    result = []
    prior = None
    for e in events:
        if e["status"] == "started":
            policy = e.get("policy")
            item = {
                "stages": [p["step"] for p in e["forecast"]["steps"]],
                "number": len(result) + 1,
                "policy": policy,
                "results": {},
                "changes": [],
            }
            if policy:
                for scope, new, old in [
                    (
                        "Task",
                        policy["base"]["checks"],
                        prior["base"]["checks"] if prior else [],
                    ),
                    ("Instance", policy["local"], prior["local"] if prior else []),
                ]:
                    for sign, source, exclude in [("+", new, old), ("−", old, new)]:
                        item["changes"].extend(
                            dict(scope=scope, sign=sign, rule=r)
                            for r in source
                            if r not in exclude
                        )
            prior = policy
            result.append(item)
        elif result and e.get("measurements"):
            result[-1]["results"].update(e["measurements"])
    return result
