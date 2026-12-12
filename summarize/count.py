import json
from pathlib import Path

text = json.loads(Path("input.json").read_text())["text"]
Path("counts.json").write_text(json.dumps({"words":len(text.split()),"lines":len(text.splitlines())}))
