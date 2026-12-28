"""Install the isolated Windows x64 video dependencies, without changing global tools."""

import base64
import hashlib
import io
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

from acg_hunter.core.config import data_dir

RUNTIME = data_dir() / "runtime/video-1.9.0"
BUNDLE = "https://registry.npmjs.org/mediabunny/-/mediabunny-1.66.8.tgz"
DIGEST = "/1FZuI/nWLOxvDSNTyTh5dYaVenQvAzfBm3c+jkVCiaPeuR1rSoEKS5plM8l8cJxp2TLD3BhNNtYVp4lHkh4Og=="
PINS = """yt-dlp==2026.12.12 --hash=sha256:76b13e5485f34841bf10807be1103bb9d8e0551c0aef9aedbfd0e8eb69d9d974
yt-dlp-ejs==0.9.0 --hash=sha256:26645e3c6ef8cf9fe1ecd99fbbc56c4e2571ee00d0e405bf042b8ceeed55659b
nodejs-wheel-binaries==24.19.0 --hash=sha256:67e3abeb9c3830cae8c8487ae8a2af7cc27dfa75af06145cee5ca7d1857c81bd"""


def node():
    return next(RUNTIME.glob("*/node.exe"), None) or next(RUNTIME.glob("*/*/node.exe"), None)


def install():
    if os.name != "nt":
        raise ValueError("Video runtime requires Windows x64")
    if RUNTIME.exists():
        print("Runtime exists. Run video.py doctor to check.")
        return
    RUNTIME.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RUNTIME.parent) as tmp:
        path = Path(tmp) / "runtime"
        pins = Path(tmp) / "packages.txt"
        pins.write_text(PINS, encoding="ascii")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "--disable-pip-version-check",
                "install",
                "--index-url",
                "https://pypi.org/simple",
                "--no-compile",
                "--only-binary=:all:",
                "--no-deps",
                "--require-hashes",
                "-r",
                str(pins),
                "--target",
                str(path),
            ],
            check=True,
        )
        with urlopen(BUNDLE, timeout=45) as resp:
            raw = resp.read(16000000)
        if hashlib.sha512(raw).digest() != base64.b64decode(DIGEST):
            raise ValueError("Mediabunny hash mismatch")
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
            for src, name in [
                ("dist/bundles/mediabunny.node.cjs", "mediabunny.cjs"),
                ("LICENSE", "Mediabunny.LICENSE"),
            ]:
                (path / name).write_bytes(archive.extractfile("package/" + src).read())
        path.rename(RUNTIME)
    print("Installed", RUNTIME)


def entry():
    install()


if __name__ == "__main__":
    entry()
