"""Bind the offline Instagram kit and a second platform preview to a verified cut."""

from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import sys
import zipfile

if __package__:
    from .server import digest, read, snapshot
else:
    from server import digest, read, snapshot


def prepare(root, kit, copy, check=lambda name: nullcontext()):
    with check("Does the MP4 match the signed-off visual report?"):
        summary, _ = snapshot(root)
        if summary["status"] != "passed":
            raise ValueError("Video run is incomplete")
        sha = digest(root / "final.mp4")
        if (
            sha != read(root / "state.json")["render"]["sha256"]
            or sha != read(root / "visual.json")["video"]
        ):
            raise ValueError("Different render")
    with check("Is the offline Instagram archive unchanged?"):
        if digest(kit) != read(kit.parent / "state.json")["prepare"]["sha256"]:
            raise ValueError("Kit was edited")
    with check("Do the packaged video, cover and captions match the cut?"):
        with zipfile.ZipFile(kit) as z:
            with z.open("video.mp4") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != sha:
                    raise ValueError("Kit belongs to another video")
            cover = z.read("cover.jpg")
            platforms = read(copy)
            instagram = platforms["Instagram Reels"]
            for field in ["caption", "comment"]:
                packaged = z.read(field + ".txt").decode()
                if field in instagram and packaged != instagram[field].strip():
                    raise ValueError(f"Instagram {field} differs from preview")
                instagram[field] = packaged
    with check("Are all accounts, visibility settings and captions present?"):
        for target in platforms.values():
            if not all(
                target.get(field, "").strip()
                for field in ("account", "visibility", "caption")
            ):
                raise ValueError("Incomplete destination")
    manifest = dict(
        sha256=sha, cover=hashlib.sha256(cover).hexdigest(), platforms=platforms
    )
    (root / "cover.jpg").write_bytes(cover)
    temp = root / "destinations.tmp"
    temp.write_text(json.dumps(manifest, indent=2))
    temp.replace(root / "destinations.json")


if __name__ == "__main__":
    prepare(*map(Path, sys.argv[1:]))
