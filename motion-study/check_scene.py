import json
import re
from pathlib import Path

request = json.loads(Path("input.json").read_text())
scene = json.loads(Path("scene.json").read_text())
if not (request.items() <= scene.items() and scene["frames"] == request["seconds"] * 24
        and len(scene["colors"]) == 3 and all(re.fullmatch("[0-9a-f]{6}", c) for c in scene["colors"])):
    raise SystemExit("Invalid palette or timeline")
print(scene["frames"], "frames")
