"""Reject common credential leaks and user state in distributable archives."""

import re
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DENY = re.compile(
    r"(?i)(?:^|/)(?:\.git|\.venv|__pycache__|\.env(?!\.example)|config\.toml|runtime|credentials)(?:/|$)|\.(?:db|sqlite3?|pyc|log|pem|key|pfx)$"
)
PATTERN = re.compile(
    rb"(?i)(?:[A-Z]:[\\/]+Users[\\/]+[^\\/\s]+|/home/[a-z0-9_-]+/|(?-i:/[U]sers/)[a-z0-9_-]+/|PHPSESSID=\d+_[a-z0-9_.%-]{12,}|Bearer\s+[a-z0-9_-]{24,}|(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])|-----BEGIN (?:RSA )?PRIVATE KEY-----)"
)


def check(name, data):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or DENY.search(name) or PATTERN.search(data):
        raise SystemExit("Review archive entry: " + name)


def audit(folder):
    count = 0
    for f in folder.iterdir():
        if f.name.endswith(".tar.gz"):
            with tarfile.open(f) as ar:
                for member in ar:
                    if member.isfile():
                        check(member.name, ar.extractfile(member).read())
                    elif not member.isdir():
                        raise ValueError("Unexpected link")
        elif f.suffix in (".zip", ".whl"):
            with zipfile.ZipFile(f) as z:
                for entry in z.infolist():
                    check(entry.filename, z.read(entry))
        else:
            continue
        count += 1
        print("Checked", f.name)
    if not count:
        raise SystemExit("No release archives")


if __name__ == "__main__":
    audit(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist")
