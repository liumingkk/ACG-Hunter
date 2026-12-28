"""Create or repair a private venv. Uninstall only the application, preserving user data."""

import argparse
import subprocess
import sys
import venv
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("action", choices=("install", "repair", "uninstall", "doctor"))
parser.add_argument("--mcp", action="store_true")
a = parser.parse_args()
if sys.version_info < (3, 11):
    parser.error("Python 3.11+ required")
env = root / ".venv"
if env.is_symlink() or env.resolve().parent != root:
    parser.error("Refusing redirected .venv")
python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def call(*args):
    subprocess.run([python, *args], check=True, cwd=root)


if a.action in ("install", "repair"):
    if env.exists() and not (env / "pyvenv.cfg").is_file():
        parser.error("Existing .venv is not a virtual environment")
    venv.EnvBuilder(with_pip=True).create(env)
    call(
        "-m",
        "pip",
        "install",
        "--upgrade",
        *(["--force-reinstall"] if a.action == "repair" else []),
        ".[mcp]" if a.mcp else ".",
    )
elif not python.exists():
    parser.error("Use install first")
if a.action == "uninstall":
    call("-m", "pip", "uninstall", "-y", "acg-hunter")
else:
    call("-m", "acg_hunter", "doctor")
