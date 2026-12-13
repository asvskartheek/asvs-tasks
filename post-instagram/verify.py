import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

data = json.loads(Path("input.json").read_text())
probe = shutil.which("ffprobe", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin")
with zipfile.ZipFile("reel.zip") as archive:
    if sorted(archive.namelist()) != ["caption.txt", "comment.txt", "cover.jpg", "video.mp4"]:
        raise ValueError("Unexpected package contents")
    for key, limit in (("caption", 2200), ("comment", 1000)):
        text = archive.read(key + ".txt").decode()
        if not text or len(text) > limit or text != data[key].strip():
            raise ValueError("Invalid " + key)
    for name, codec in (("video.mp4", "h264"), ("cover.jpg", "mjpeg")):
        path = Path(archive.extract(name))
        if name == "video.mp4":
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != data["sha256"]:
                    raise ValueError("Video changed since inspection")
        info = json.loads(subprocess.check_output([
            probe, "-v", "error", "-select_streams", "v:0", "-show_streams",
            "-show_format", "-of", "json", str(path)]))
        track = info["streams"][0]
        if track["codec_name"] != codec or track["width"] * 16 != track["height"] * 9:
            raise ValueError("Expected upright 9:16 " + codec)
        if name == "video.mp4" and data["cover_ms"] >= float(info["format"]["duration"]) * 1000:
            raise ValueError("Cover outside video")
