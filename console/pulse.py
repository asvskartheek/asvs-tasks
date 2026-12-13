"""One monotonic clock for all tasks, independent of open tabs."""

from collections import deque
from pathlib import Path
from threading import Event, Lock, Thread
import json
import time
import uuid


class Tracker:
    def __init__(self, collect, journal=None):
        self.collect = collect
        self.journal = Path(journal) if journal else None
        self.stop = Event()
        self.mutex = Lock()
        self.boot = uuid.uuid4().hex
        self.stats = {"scans": 0, "missed": 0, "errors": 0, "changes": 0}
        self.latest = None
        self.intervals = deque(maxlen=60)
        self.previous = None
        self.states = {}
        self.thread = Thread(target=self.run, daemon=True, name="console-scan")

    def start(self):
        self.scan()
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join(3)

    def run(self):
        deadline = self.previous + 1
        while not self.stop.wait(max(0, deadline - time.monotonic())):
            self.scan()
            deadline += 1
            now = time.monotonic()
            if now >= deadline:
                skipped = int(now - deadline) + 1
                deadline += skipped
                self.stats["missed"] += skipped

    def scan(self):
        with self.mutex:
            start = time.monotonic()
            if self.previous is not None:
                self.intervals.append(round((start - self.previous) * 1000))
            self.previous = start
            self.stats["scans"] += 1
            try:
                cards, details = self.collect()
                unavailable = [
                    c["id"] for c in cards if c["state"] == "Feed unavailable"
                ]
                states = {
                    c["id"]: dict(
                        state=c["state"],
                        stages=c.get("stage", []),
                        iteration=c.get("iteration"),
                        open=c.get("openFindings"),
                        updated=c.get("updated"),
                    )
                    for c in cards
                }
                if self.states != states:
                    self.stats["changes"] += 1
                    if self.journal:
                        self.save(states)
                    self.states = states
                self.stats.update(
                    checked=time.time(),
                    feeds=len(cards),
                    unavailable=unavailable,
                    scanMs=round(1000 * (time.monotonic() - start), 1),
                    intervalMs=list(self.intervals),
                    boot=self.boot,
                    healthy=not unavailable,
                )
                self.latest = (cards, details, dict(self.stats))
            except Exception as exc:
                self.stats["errors"] += 1
                self.stats.update(healthy=False, error=type(exc).__name__)
                if self.latest:
                    self.latest = (*self.latest[:2], dict(self.stats))

    def save(self, states):
        if self.journal.exists() and self.journal.stat().st_size > 2_000_000:
            self.journal.replace(self.journal.with_suffix(".previous"))
        with self.journal.open("a") as file:
            file.write(json.dumps(dict(time=time.time(), tasks=states)) + "\n")

    def board(self, selected):
        latest = self.latest
        if latest is None:
            raise KeyError("No scan")
        cards, details, stats = latest
        selected = selected or cards[0]["id"]
        if selected not in details:
            raise KeyError(selected)
        return dict(
            detail=details[selected], selected=selected, cards=cards, pulse=stats
        )
