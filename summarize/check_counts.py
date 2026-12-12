import json
import re
from pathlib import Path

text = json.loads(Path("input.json").read_text())["text"]
counts = json.loads(Path("counts.json").read_text())
expected = {"words":len(re.findall(r"\S+", text)), "lines":len(text.splitlines())}
if counts != expected:
    raise SystemExit(f"Expected {expected}")
print(counts)
