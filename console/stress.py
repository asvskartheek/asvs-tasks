"""Bounded read-only load test for a local monitor."""

import argparse
import json
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def load(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(json.load(response)[2]["updateDataModel"]["value"]["payload"])


def measure(origin, requests, clients):
    base = origin + "/messages"
    cards = load(base)["board"]["cards"]
    ids = [card["id"] for card in cards]

    def poll(i):
        key = ids[i % len(ids)]
        start = time.monotonic()
        try:
            board = load(base + "?task=" + key)
            if board.get("instanceKey") != key or board["board"]["selected"] != key:
                return None
            return round((time.monotonic() - start) * 1000, 1)
        except (OSError, ValueError, KeyError):
            return None

    with ThreadPoolExecutor(max_workers=clients) as pool:
        values = sorted(v for v in pool.map(poll, range(requests)) if v is not None)
    return dict(
        requests=requests,
        clients=clients,
        ok=len(values),
        p50_ms=statistics.median(values) if values else None,
        p95_ms=values[int(len(values) * 0.95)] if values else None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=4817)
    parser.add_argument("--requests", type=int, default=48)
    parser.add_argument("--clients", type=int, default=12)
    args = parser.parse_args()
    if not 1 <= args.clients <= 24 or not 1 <= args.requests <= 500:
        parser.error("Use 1 to 24 clients and 1 to 500 requests")
    result = measure(f"http://127.0.0.1:{args.port}", args.requests, args.clients)
    print(json.dumps(result))
    raise SystemExit(result["ok"] != args.requests)
