"""Reject common credential leaks and user state in distributable archives."""

import re
import stat
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DENY = re.compile(
    r"(?i)(?:^|/)(?:\.git|\.venv|__pycache__|\.env(?!\.example)|config\.toml|runtime|credentials|secrets|\.env\.(?!example$)[^/]+)(?:/|$)|\.(?:acgh-backup\.json|cookie[s]?|session|db|sqlite3?|pyc|log|pem|key|pfx)$"
)
PATTERN = re.compile(
    rb"(?i)(?:[A-Z]:[\\/]+Users[\\/]+[^\\/\s]+|/home/[a-z0-9_-]+/|(?-i:/[U]sers/)[a-z0-9_-]+/|PHPSESSID=\d+_[a-z0-9_.%-]{12,}|Bearer\s+[a-z0-9_-]{24,}|(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])|-----BEGIN (?:RSA )?PRIVATE KEY-----)"
)


ASSIGNMENT = re.compile(
    rb"""(?i)\b(?:BANGUMI_ACCESS_TOKEN|PIXIV_PHPSESSID|ACG_SERPER_API_KEY|GOOGLE_CSE_API_KEY|X-API-KEY)["']?\s*[:=]\s*["']?[a-z0-9._%+/=-]{16,}"""
)


def check(name, data):
    path = PurePosixPath(name)
    if (
        not path.parts
        or "\\" in name
        or ":" in name
        or any(p.endswith((" ", ".")) for p in name.split("/"))
        or path.is_absolute()
        or ".." in path.parts
        or path.suffix.lower()
        in {".dll", ".exe", ".pyd", ".so", ".dylib", ".node", ".whl", ".zip", ".msi", ".tgz"}
        or DENY.search(name)
        or PATTERN.search(data)
        or ASSIGNMENT.search(data)
    ):
        raise SystemExit("Review archive entry: " + name)


def unique(seen, name):
    check(name, b"")
    key = PurePosixPath(name).as_posix().casefold()
    if key in seen:
        raise ValueError("Duplicate archive entry")
    seen.add(key)


def audit(folder):
    count = 0
    for f in sorted(folder.iterdir()):
        seen = set()
        if f.name.endswith(".tar.gz"):
            with tarfile.open(f) as ar:
                for member in ar:
                    unique(seen, member.name)
                    if member.isfile():
                        check(member.name, ar.extractfile(member).read())
                    elif not member.isdir():
                        raise ValueError("Unexpected link")
        elif f.suffix in (".zip", ".whl"):
            with zipfile.ZipFile(f) as z:
                for entry in z.infolist():
                    unique(seen, entry.filename)
                    if stat.S_ISLNK(entry.external_attr >> 16):
                        raise ValueError("Unexpected link")
                    check(entry.filename, z.read(entry))
        else:
            continue
        count += 1
        print("Checked", f.name)
    if not count:
        raise SystemExit("No release archives")


if __name__ == "__main__":
    audit(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist")
