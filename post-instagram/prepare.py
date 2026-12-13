import json
from pathlib import Path
import shutil
import subprocess
import zipfile

data = json.loads(Path("input.json").read_text())
video = Path(data["video"])
if not video.is_absolute() or video.suffix.lower() != ".mp4" or not video.is_file():
    raise ValueError("Expected an absolute path to a local MP4")
ffmpeg = shutil.which("ffmpeg", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin")
if not ffmpeg:
    raise RuntimeError("Install FFmpeg first")
subprocess.run([ffmpeg, "-v", "error", "-ss", str(data["cover_ms"]/1000),
                "-i", str(video), "-frames:v", "1", "-q:v", "2", "cover.jpg"], check=True)
with zipfile.ZipFile("reel.zip", "w") as archive:
    archive.write(video, "video.mp4")
    archive.write("cover.jpg")
    for key in ("caption", "comment"):
        archive.writestr(key + ".txt", data[key].strip())
