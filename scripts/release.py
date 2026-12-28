"""Build twice from the same immutable Git tree and export verified local artifacts."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from audit import audit
from bundle import semver, version_at
from package_source import ROOT, export, git, head, package


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(commit, work, uv):
    root = work / "snapshot"
    out = work / "packages"
    names = export(commit, root)
    version = version_at(root)
    package(root, names, out)

    def run(*args):
        subprocess.run(args, cwd=root, check=True)

    run(sys.executable, "-B", "scripts/sbom.py", "--check")
    run(sys.executable, "-B", "scripts/build_workbuddy.py", "--out", out)
    rows = json.loads((root / "compliance/DEPENDENCY_LICENSES.json").read_bytes())
    constraints = work / "build.txt"
    constraints.write_text(
        "".join(f"{r['name']}=={r['version']}\n" for r in rows if r["group"] == "build"),
        encoding="ascii",
    )
    run(
        uv,
        "build",
        "--offline",
        "--build-constraints",
        constraints,
        "--python",
        sys.executable,
        "--out-dir",
        out,
    )
    expected = {
        f"acg_hunter-{version}-py3-none-any.whl",
        f"acg_hunter-{version}.tar.gz",
        f"ACG-Hunter-{version}-source.zip",
        f"acg-hunter-workbuddy-{version}.zip",
    }
    archives = {p.name for p in out.iterdir() if p.name != ".gitignore"}
    if archives != expected:
        raise ValueError(f"Unexpected packages: {archives}")
    with zipfile.ZipFile(out / f"acg-hunter-workbuddy-{version}.zip") as z:
        manifest = json.loads(z.read("acg-hunter/.codebuddy-plugin/plugin.json"))
        if manifest["version"] != semver(version):
            raise ValueError("WorkBuddy version mismatch")
    with zipfile.ZipFile(out / f"acg_hunter-{version}-py3-none-any.whl") as z:
        for filename in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"):
            if (
                z.read(f"acg_hunter-{version}.dist-info/licenses/{filename}")
                != (root / filename).read_bytes()
            ):
                raise ValueError("Wheel license mismatch")
    audit(out)
    shutil.copyfile(root / "compliance/SBOM.spdx.json", out / "SBOM.spdx.json")
    return out, {k: digest(out / k) for k in sorted(archives | {"SBOM.spdx.json"})}


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--candidate",
        action="store_true",
        help="Check an untagged commit without claiming a release tag",
    )
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    commit = head()
    version = version_at(ROOT)
    tag = "v" + semver(version)
    dest = (args.out or ROOT / "dist" / (version + ("-check" if args.candidate else ""))).resolve()
    if dest.exists():
        raise FileExistsError("Choose a new output folder")

    def validate_ref():
        if head() != commit or (
            not args.candidate
            and git("rev-parse", f"refs/tags/{tag}^{{commit}}").decode().strip() != commit
        ):
            raise ValueError("HEAD or release tag mismatch")

    validate_ref()
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("uv is required on PATH")
    os.environ.update(PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1", UV_OFFLINE="1")
    os.environ.pop("UV_PROJECT_ENVIRONMENT", None)
    with tempfile.TemporaryDirectory() as tmp:
        out, hashes = build(commit, Path(tmp) / "a", uv)
        _, second = build(commit, Path(tmp) / "b", uv)
        if hashes != second:
            raise ValueError(
                f"Non-reproducible artifacts: {[k for k in hashes if hashes[k] != second[k]]}"
            )
        validate_ref()
        record = dict(
            version=version,
            commit=commit,
            tag=None if args.candidate else tag,
            source_date_epoch=int(os.environ["SOURCE_DATE_EPOCH"]),
            python=platform.python_version(),
            platform=platform.system() + "-" + platform.machine(),
            uv=subprocess.check_output([uv, "--version"]).decode().strip(),
            builds_compared=2,
            sha256=hashes.copy(),
        )
        (out / "BUILD.json").write_text(
            json.dumps(record, indent=2) + "\n", encoding="utf8", newline="\n"
        )
        hashes["BUILD.json"] = digest(out / "BUILD.json")
        dest.mkdir(parents=True)
        for k in hashes:
            shutil.copyfile(out / k, dest / k)
        (dest / "SHA256SUMS.txt").write_text(
            "".join(f"{v}  {k}\n" for k, v in hashes.items()), encoding="ascii", newline="\n"
        )
        print("Verified", commit, dest)


if __name__ == "__main__":
    main()
