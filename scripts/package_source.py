"""Export regular files from the committed tree only, independent of checkout filters."""

import io
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path

from audit import check
from bundle import version_at, write_entry

ROOT = Path(__file__).resolve().parents[1]


def git(*args, data=None):
    return subprocess.check_output(["git", *args], cwd=ROOT, input=data)


def head():
    commit = git("rev-parse", "--verify", "HEAD").decode().strip()
    if git("status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"):
        raise ValueError("Release requires a clean committed tree")
    os.environ["SOURCE_DATE_EPOCH"] = git("show", "-s", "--format=%ct", commit).decode().strip()
    return commit


def export(commit, root):
    files = {}
    for record in git("ls-tree", "-rz", commit).split(b"\0")[:-1]:
        meta, name = record.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ValueError("Only regular files are distributable")
        files[name.decode("utf8")] = oid
    stream = io.BytesIO(git("cat-file", "--batch", data=b"\n".join(files.values()) + b"\n"))
    for name, oid in files.items():
        actual, kind, size = stream.readline().split()
        data = stream.read(int(size))
        if actual != oid or kind != b"blob" or stream.read(1) != b"\n":
            raise ValueError("Invalid Git object")
        check(name, data)
        if name.endswith(".cmd"):
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(data)
    return sorted(files)


def package(root, names, folder):
    out = folder / f"ACG-Hunter-{version_at(root)}-source.zip"
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w") as z:
        for name in names:
            write_entry(z, "ACG-Hunter/" + name, (root / name).read_bytes())
    return out


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        print(package(root, export(head(), root), ROOT / "dist"))
