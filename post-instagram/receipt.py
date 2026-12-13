"""Record browser observations outside the retryable preparation step."""
import argparse
import json
from pathlib import Path
import re
import time

parser = argparse.ArgumentParser()
parser.add_argument("request", type=Path)
parser.add_argument("account")
parser.add_argument("event", choices=["sharing", "published", "commenting", "verified"])
parser.add_argument("url", nargs="?")
args = parser.parse_args()
digest = json.loads(args.request.read_text())["sha256"]
account = args.account.lower().lstrip("@")
if not re.fullmatch("[a-f0-9]{64}", digest) or not re.fullmatch(r"[a-z0-9_][a-z0-9_.]{0,29}", account):
    parser.error("Invalid account or video digest")
folder = Path(__file__).resolve().parent / "runs" / account / digest
folder.mkdir(parents=True, exist_ok=True)
events = ["sharing", "published", "commenting", "verified"]
index = events.index(args.event)
if index and not (folder / events[index-1]).exists():
    parser.error("Missing preceding event")
if index and not re.fullmatch(r"https://www\.instagram\.com/(reel|p)/[\w-]+/?", args.url or ""):
    parser.error("Supply the observed Instagram permalink")
if index > 1 and args.url != json.loads((folder / "published").read_text())["url"]:
    parser.error("Permalink changed")
with (folder / args.event).open("x") as stream:
    json.dump(dict(time=time.time(), url=args.url), stream)
print(folder)
