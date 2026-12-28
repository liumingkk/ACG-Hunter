"""Install only a built wheel into a fresh environment, then test optional MCP over stdio."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from bundle import version_at

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    version = version_at(ROOT)
    wheel = args.folder.resolve() / f"acg_hunter-{version}-py3-none-any.whl"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            ("ACGH_", "ACG_", "BANGUMI_", "PIXIV_", "GOOGLE_", "PYTHON", "VIRTUAL_ENV", "UV_PROJECT")
        )
    }
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        env.update(ACGH_VAULT="0", ACGH_HOME=str(base / "data"), PYTHONUTF8="1", PYTHONNOUSERSITE="1")
        if args.offline:
            env["UV_OFFLINE"] = "1"

        def run(*argv, cwd=base):
            return subprocess.check_output(argv, cwd=cwd, env=env, timeout=150).decode("utf8")

        run("uv", "venv", "--python", sys.executable, "venv")
        scripts = base / "venv" / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        cli = scripts / ("acgh.exe" if os.name == "nt" else "acgh")
        run("uv", "pip", "install", "--python", python, "--no-deps", wheel)
        if run(cli, "--version").strip() != version or "35615" not in run(cli, "aliases", "雷姆"):
            raise ValueError("Installed CLI failed")
        run(cli, "doctor")
        run(cli, "config", "backup", "settings.acgh-backup.json")
        run(cli, "config", "restore", "settings.acgh-backup.json", "--apply")
        env["UV_PROJECT_ENVIRONMENT"] = str(base / "venv")
        run(
            "uv",
            "sync",
            "--frozen",
            "--extra",
            "mcp",
            "--no-install-project",
            "--python",
            sys.executable,
            cwd=ROOT,
        )
        run("uv", "pip", "install", "--python", python, f"acg-hunter[mcp] @ {wheel.as_uri()}")
        run("uv", "pip", "check", "--python", python)
        run(
            python,
            "-I",
            "-c",
            "import mcp,acg_hunter,sys,pathlib\nif not pathlib.Path(acg_hunter.__file__).is_relative_to(sys.prefix): raise RuntimeError('Not installed')",
        )
        (base / "test_mcp.py").write_bytes((ROOT / "tests/test_mcp.py").read_bytes())
        run(python, "-m", "unittest", "-v", "test_mcp")
        print("Clean wheel, config, doctor, aliases and MCP passed", version)


if __name__ == "__main__":
    main()
