"""Launch independent, account-free regression cases. Run from an installed environment."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests/regression"


def run(*args, cwd=ROOT):
    subprocess.run([sys.executable, "-B", *args], cwd=cwd, check=True, timeout=150)


def main():
    if not __debug__:
        raise RuntimeError("Regression assertions must be enabled")
    for k in (
        "BANGUMI_ACCESS_TOKEN",
        "PIXIV_PHPSESSID",
        "ACG_SERPER_API_KEY",
        "GOOGLE_CSE_API_KEY",
        "GOOGLE_CSE_ID",
        "ACGH_PROXY",
        "ACGH_CONFIG",
        "PYTHONOPTIMIZE",
    ):
        os.environ.pop(k, None)
    os.environ.update(ACGH_VAULT="0", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    if "--video" in sys.argv:
        from acg_hunter.video.setup_runtime import RUNTIME, node

        if not node():
            raise RuntimeError("Run acgh video-install")
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [node(), CASES / "fixture.cjs", RUNTIME / "mediabunny.cjs"], cwd=tmp, check=True
            )
            run(CASES / "video_case.py", cwd=tmp)
    with tempfile.TemporaryDirectory() as folder:
        os.environ["ACGH_HOME"] = folder
        run("-m", "unittest", "discover", "-v", "-s", "tests")
        for test in sorted(CASES.glob("*_case.py")):
            if test.stem != "video_case":
                run(test, cwd=folder)


if __name__ == "__main__":
    main()
