"""Build a standalone task. No repository snapshot, caches or credentials."""
import hashlib
from pathlib import Path
import sys
import zipfile

import yaml

base = Path(__file__).resolve().parent
runtime = base / "runtime"


def build(source, target):
    spec = yaml.safe_load((source / "task.yaml").read_text())
    scripts = {step[k] for step in spec["steps"] for k in ("worker", "verify")}
    scripts.update(spec.get("helpers", []))
    if spec.get("probe"):
        scripts.add(spec["probe"])
    if any(Path(name).name != name or not name.endswith(".py") or name=="runtime.py" for name in scripts):
        raise ValueError("Only standalone Python scripts are supported")
    files = [source / name for name in sorted(scripts | {"task.yaml", "requirements.txt", "README.md", "example.json"})]
    files += [runtime / "task", runtime / "runtime.py"]
    if spec["id"]=="create-video":
        files.append(base / "console" / "cycles.py")
    if any(p.is_symlink() or not p.is_file() for p in files):
        raise ValueError("Only regular files are allowed")
    with zipfile.ZipFile(target, "w") as archive:
        for p in files:
            entry = zipfile.ZipInfo(p.name)
            entry.external_attr = (0o100755 if p.name=="task" else 0o100644) << 16
            archive.writestr(entry, p.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    return hashlib.sha256(target.read_bytes()).hexdigest()


if __name__ == "__main__":
    path = Path(sys.argv[1]).resolve()
    print(build(path, base / (path.name + ".zip")))
