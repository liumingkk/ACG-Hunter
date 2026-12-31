"""Compare historic project code to a Git archive of upstream source, without executing it."""

import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = {".py", ".worker", ".js", ".ts", ".cjs", ".mjs", ".go", ".kt", ".rs", ".cpp"}
WINDOW = 8


def windows(data):
    lines = [re.sub(rb"\s+", b"", line) for line in data.splitlines()]
    lines = [line for line in lines if len(line) > 2]
    return {tuple(lines[i : i + WINDOW]) for i in range(len(lines) - WINDOW + 1)}


def git(*args, data=None):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT, input=data)


def compare(archive):
    upstream = set()
    content = set()
    with zipfile.ZipFile(archive) as z:
        revision = z.comment.decode("ascii")
        if not re.fullmatch("[0-9a-f]{40,64}", revision):
            raise ValueError("Expected an archive with a Git revision")
        for file in z.infolist():
            if Path(file.filename).suffix in EXTENSIONS:
                data = z.read(file)
                if data.strip():
                    upstream.update(windows(data))
                    content.add(data)
    if not content:
        raise ValueError("No code found")
    ids = set()
    seen = set()
    matches = []
    for commit in git("rev-list", "--all").splitlines():
        for row in git(
            "ls-tree", "-rz", commit.decode(), "--", "src", "tests", "integrations", "scripts"
        ).split(b"\0"):
            if not row:
                continue
            info, path = row.split(b"\t", 1)
            mode, kind, oid = info.split()
            if kind != b"blob" or oid in ids or Path(path.decode()).suffix not in EXTENSIONS:
                continue
            ids.add(oid)
    ordered = sorted(ids)
    stream = io.BytesIO(git("cat-file", "--batch", data=b"\n".join(ordered) + b"\n"))
    for oid in ordered:
        actual, kind, size = stream.readline().split()
        data = stream.read(int(size))
        if actual != oid or kind != b"blob" or stream.read(1) != b"\n":
            raise ValueError("Invalid Git object")
        if not data.strip():
            continue
        seen.add(oid)
        count = len(windows(data) & upstream)
        if count or data in content:
            matches.append(dict(blob=oid.decode()[:12], identical=data in content, windows=count))
    if not seen:
        raise ValueError("No local code found")
    print(
        json.dumps(
            dict(
                upstream=revision[:12],
                upstream_unique=len(content),
                local_unique=len(seen),
                matches=matches,
            )
        )
    )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Provide at least one upstream zip from git archive")
    for archive in sys.argv[1:]:
        compare(archive)
