"""Generate an offline SPDX inventory from reviewed metadata, not the host environment."""

import json
import re
import sys
import tomllib
import uuid
from pathlib import Path

from bundle import version_at

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "compliance"


def inventory():
    rows = json.loads((DIR / "DEPENDENCY_LICENSES.json").read_bytes())
    lock = tomllib.loads((ROOT / "uv.lock").read_text("utf8"))
    expected = sorted((p["name"], p["version"]) for p in lock["package"] if p["name"] != "acg-hunter")
    if expected != sorted((r["name"], r["version"]) for r in rows if r["group"] == "mcp"):
        raise ValueError("Review license inventory after dependency changes")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))
    build = {f"{r['name']}=={r['version']}" for r in rows if r["group"] == "build"}
    if not set(project["build-system"]["requires"]).issubset(build):
        raise ValueError("Review build backend pins")
    media = (ROOT / "src/acg_hunter/video/setup_runtime.py").read_text("utf8")
    pins = re.findall(r"([\w-]+)==([\d.]+) --hash", media)
    pins += re.findall(r"/(mediabunny)-([\d.]+)\.tgz", media)
    pins += re.findall(
        r'"(libtorrent)-([\d.]+)-cp', (ROOT / "src/acg_hunter/downloaders/dmhy.py").read_text("utf8")
    )
    if sorted(pins) != sorted((r["name"], r["version"]) for r in rows if r["group"] == "media"):
        raise ValueError("Review optional runtime pins")
    return rows


def generate():
    version = version_at(ROOT)
    root = "SPDXRef-acg-hunter"
    common = dict(filesAnalyzed=False, copyrightText="NOASSERTION", licenseConcluded="NOASSERTION")
    packages = [
        dict(
            common,
            SPDXID=root,
            name="acg-hunter",
            versionInfo=version,
            downloadLocation="NOASSERTION",
            licenseDeclared="Apache-2.0",
        )
    ]
    links = [
        dict(spdxElementId="SPDXRef-DOCUMENT", relationshipType="DESCRIBES", relatedSpdxElement=root)
    ]
    for r in inventory():
        name, v, group, declared = (r[k] for k in ("name", "version", "group", "declared"))
        key = f"SPDXRef-{name}-{v}"
        npm = name == "mediabunny"
        location = (
            f"https://registry.npmjs.org/{name}/-/{name}-{v}.tgz"
            if npm
            else f"https://pypi.org/project/{name}/{v}/"
        )
        license_id = "NOASSERTION" if declared in ("PSF", "BSD") else declared
        packages.append(
            dict(
                common,
                SPDXID=key,
                name=name,
                versionInfo=v,
                downloadLocation=location,
                licenseDeclared=license_id,
                comment=f"{group} metadata: {declared}"
                + (f". {r['evidence']}" if "evidence" in r else ""),
                externalRefs=[
                    dict(
                        referenceCategory="PACKAGE-MANAGER",
                        referenceType="purl",
                        referenceLocator=f"pkg:{'npm' if npm else 'pypi'}/{name}@{v}",
                    )
                ],
            )
        )
        kind = "BUILD_DEPENDENCY_OF" if group == "build" else "OPTIONAL_DEPENDENCY_OF"
        links.append(dict(spdxElementId=key, relationshipType=kind, relatedSpdxElement=root))
    created = "2026-12-31T17:25:00Z"
    uid = uuid.uuid5(uuid.NAMESPACE_URL, created + json.dumps(packages, sort_keys=True))
    return dict(
        spdxVersion="SPDX-2.3",
        dataLicense="CC0-1.0",
        SPDXID="SPDXRef-DOCUMENT",
        name=f"acg-hunter-{version}",
        documentNamespace=f"https://spdx.org/spdxdocs/acg-hunter-{uid}",
        creationInfo=dict(created=created, creators=["Tool: acg-hunter-sbom-1"]),
        packages=packages,
        relationships=links,
    )


if __name__ == "__main__":
    dest = DIR / "SBOM.spdx.json"
    text = json.dumps(generate(), indent=2) + "\n"
    if "--check" in sys.argv:
        if text != dest.read_text("utf8"):
            raise SystemExit("SBOM out of date")
    else:
        dest.write_text(text, encoding="utf8", newline="\n")
