"""Read local source snapshots only from a task owner's registry."""

import hashlib
import os
from pathlib import Path
import re
import stat

MAX_BYTES = 128 * 1024
MAX_LINES = 4096
EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".css",
    ".html",
    ".rs",
    ".go",
    ".rb",
    ".java",
    ".swift",
    ".kt",
    ".c",
    ".cpp",
    ".h",
    ".vue",
    ".svelte",
    ".sql",
    ".sh",
    ".md",
}


def _snapshot(name, location):
    if not isinstance(name, str) or not re.fullmatch(
        r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}", name
    ):
        return None
    if not isinstance(location, str):
        return None
    path = Path(location)
    if (
        not path.is_absolute()
        or path.suffix.lower() not in EXTENSIONS
        or path.resolve() != path
        or path.name.startswith(".")
    ):
        return None
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_BYTES:
            return None
        raw = f.read(MAX_BYTES + 1)
    if len(raw) != info.st_size or b"\0" in raw:
        return None
    text = raw.decode("utf-8")
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    if len(lines) > MAX_LINES or any(len(s) > 4096 for s in lines):
        return None
    return dict(
        name=name,
        hash=hashlib.sha256(raw).hexdigest(),
        lines=[s.removesuffix("\r") for s in lines],
    )


def sources(spec):
    """Invalid or missing files cannot interfere with other tasks."""
    files = spec.get("sources", {})
    if not isinstance(files, dict) or len(files) > 4:
        return []
    result = []
    for name, location in files.items():
        try:
            source = _snapshot(name, location)
        except (OSError, RuntimeError, ValueError):
            continue
        if source:
            result.append(source)
    return result


def validate_source(spec, anchor):
    """Bind a reference to exact bytes without copying source or paths to messages."""
    if (
        not isinstance(anchor, dict)
        or set(anchor) != {"kind", "name", "hash", "start", "end"}
        or anchor["kind"] != "code"
    ):
        raise ValueError("Invalid code reference")
    a, b = anchor["start"], anchor["end"]
    for source in sources(spec):
        if source["name"] == anchor["name"] and source["hash"] == anchor["hash"]:
            if (
                type(a) is int
                and type(b) is int
                and 1 <= a <= b <= len(source["lines"])
            ):
                where = f"L{a}" if a == b else f"L{a}-L{b}"
                return f"Code {source['name']} {where} SHA256 {source['hash']}."
    raise ValueError("Invalid or outdated source selection")
