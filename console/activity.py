"""Read only public messages and turn boundaries from explicitly linked local sessions."""

from datetime import datetime
from pathlib import Path
import threading
import json

_lock = threading.Lock()
_cache = {}


def activity(spec):
    if not spec.get("chat"):
        return {}
    path = Path(spec["chat"])
    if not path.name.endswith(spec["thread"] + ".jsonl"):
        raise ValueError("Wrong thread")
    with _lock, path.open("rb") as stream:
        stat = path.stat()
        key = (path, spec["since"])
        offset, state = _cache.get(key, (0, {}))
        if offset > stat.st_size or state.get("inode") != stat.st_ino:
            offset, state = 0, dict(inode=stat.st_ino, notes=[], updates=[])
        stream.seek(offset)
        while line := stream.readline():
            if not line.endswith(b"\n"):
                break
            offset = stream.tell()
            if b'"event_msg"' not in line or len(line) > 262144:
                continue
            event = json.loads(line)
            if event["type"] != "event_msg":
                continue
            t = datetime.fromisoformat(event["timestamp"]).timestamp()
            if t < spec["since"]:
                continue
            payload = event["payload"]
            if payload.get("thread_id", spec["thread"]) != spec["thread"]:
                continue
            kind = payload["type"]
            if kind == "task_started":
                state.update(active=True, start=t, turn=payload["turn_id"], updates=[])
            elif kind in ("task_complete", "turn_aborted") and payload.get(
                "turn_id"
            ) == state.get("turn"):
                state.update(active=False, end=t)
            elif (
                kind == "item_completed" and payload.get("thread_id") == spec["thread"]
            ):
                item = payload["item"]
                if item.get("type") not in ("AgentMessage", "UserMessage"):
                    continue
                body = " ".join(
                    c["text"]
                    for c in item.get("content", [])
                    if c.get("type") in ("text", "Text")
                ).strip()
                if not body or body.startswith(("<", " #", "/")):
                    continue
                if item["type"] == "UserMessage":
                    state["notes"].append(dict(id=item["id"], time=t, text=body[:4000]))
                elif item.get("phase") in ("commentary", "final_answer"):
                    state["updates"].append(dict(time=t, text=body[:700]))
        _cache[key] = offset, state
        return {
            k: state[k]
            for k in ("start", "active", "end", "notes", "updates")
            if k in state
        }
