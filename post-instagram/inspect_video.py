"""Create a private review sheet and request skeleton from one local MP4."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

video = Path(sys.argv[1]).resolve(strict=True)
duration = float(subprocess.check_output([
    "ffprobe", "-v", "error", "-show_entries", "format=duration",
    "-of", "csv=p=0", str(video)]))
with video.open("rb") as stream:
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
subprocess.run(["ffmpeg", "-loglevel", "error", "-n", "-i", str(video),
                "-vf", f"fps={12/duration},scale=180:-2,tile=6x2",
                "-frames:v", "1", "review.jpg"], check=True)
print(json.dumps(dict(video=str(video), sha256=digest, cover_ms=0,
                      caption="", comment=""), indent=2))
