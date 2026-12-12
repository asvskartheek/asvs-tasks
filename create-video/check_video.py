import json
import re
import subprocess
from pathlib import Path
from imageio_ffmpeg import get_ffmpeg_exe

seconds = json.loads(Path("input.json").read_text())["seconds"]
p = subprocess.run([get_ffmpeg_exe(), "-hide_banner", "-xerror", "-i", "film.mp4",
                    "-map", "0:v:0", "-f", "framemd5", "-"], text=True, capture_output=True, check=True)
frames = [line.split(",")[-1].strip() for line in p.stdout.splitlines() if not line.startswith("#")]
if not (re.search(r"Video: h264.*360x640.*24 fps", p.stderr)
        and "Audio:" not in p.stderr and len(frames) == 24*seconds
        and len(set(frames)) > len(frames)//2):
    raise SystemExit("Expected a moving, silent 360x640 H.264 video at 24 fps for the requested duration")
print(f"Decoded {len(frames)} frames, silent, 360x640, 24 fps")
