import json
from pathlib import Path

request = json.loads(Path("input.json").read_text())
palettes = {"lagoon": ["082939","55dbbc","fae5a4"], "dusk": ["23174b","e76883","ffc778"]}
scene = dict(request, colors=palettes[request["palette"]], frames=request["seconds"] * 24)
Path("scene.json").write_text(json.dumps(scene))
