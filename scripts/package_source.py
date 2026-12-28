"""Create a source ZIP from Git's non-ignored project files without including repository metadata."""

import subprocess
import tomllib
import zipfile
from pathlib import Path

from audit import check

ROOT = Path(__file__).resolve().parents[1]


def build():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
    out = ROOT / "dist" / f"ACG-Hunter-{version}-source.zip"
    out.parent.mkdir(exist_ok=True)
    names = (
        subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
        )
        .decode("utf8")
        .split("\0")
    )
    payload = {}
    for name in sorted(set(names) - {""}):
        f = ROOT / name
        if f.is_symlink() or not f.resolve().is_relative_to(ROOT):
            raise ValueError("Unexpected link")
        data = f.read_bytes()
        check(name, data)
        payload[name] = data
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in payload.items():
            z.writestr("ACG-Hunter/" + name, data)
    print(out)


if __name__ == "__main__":
    build()
