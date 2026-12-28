"""Build a self-contained WorkBuddy bundle from tracked code and adapter documents."""

import argparse
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "integrations/workbuddy"
LAUNCHERS = {
    "scripts/lookup": "search-raw",
    "scripts/google_search": "google",
    "skills/bangumi-api/scripts/bangumi": "bangumi",
    "skills/bangumi-api/scripts/bangumi_auth": "bangumi-login",
    "skills/baidu-baike/scripts/baike": "baike",
    "skills/moegirl/scripts/moegirl": "moegirl",
    "skills/wikipedia-research/scripts/wiki": "wiki",
    "skills/pixiv/scripts/pixiv": "pixiv",
    "skills/pixiv/scripts/pixiv_client": "pixiv-login",
    "skills/book-download/scripts/books": "books",
    "skills/video-download/scripts/video": "video",
    "skills/video-download/scripts/setup_runtime": "video-install",
    **{
        "skills/ikuuu-vpn-control/scripts/vpn_" + name: "vpn-" + cmd
        for name, cmd in [("status", "status"), ("proxy", "run"), ("ensure", "ensure")]
    },
}


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
    output = folder / f"acg-hunter-workbuddy-{version}.zip"
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for parent, sub, extensions in [
            (ADAPTER, "", {".md", ".json"}),
            (ROOT / "src" / "acg_hunter", "lib/acg_hunter/", {".py", ".json", ".worker", ".cjs"}),
        ]:
            for f in sorted(parent.rglob("*")):
                if f.suffix in extensions and f.is_file() and not f.is_symlink():
                    z.write(f, "acg-hunter/" + sub + f.relative_to(parent).as_posix())
        for name, command in LAUNCHERS.items():
            level = name.count("/")
            launcher = f"""from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[{level}]/'lib'))
from acg_hunter.cli import main
raise SystemExit(main(['{command}',*sys.argv[1:]]))
"""
            z.writestr("acg-hunter/" + name + ".py", launcher)
        for folder, service, script in [
            ("bangumi-api", "bangumi", "bangumi_auth"),
            ("pixiv", "pixiv", "pixiv_client"),
        ]:
            z.writestr(
                f"acg-hunter/skills/{folder}/scripts/setup-{service}.cmd",
                '@echo off\r\nchcp 65001 >nul\r\npython -B -X utf8 "%~dp0'
                + script
                + '.py"\r\npause\r\n',
            )
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    print(build(parser.parse_args().out))
