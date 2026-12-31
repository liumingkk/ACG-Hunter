# Development and release

Use Python 3.11+, Git, uv 0.14.0 and Ruff 0.17.8. The runtime version in `src/acg_hunter/__init__.py` drives Hatchling, the CLI and the WorkBuddy manifest. RC4 uses `2.0.0rc4` for Python and `v2.0.0-rc.4` as its release tag. Branch pushes and pull requests run CI on Windows, Ubuntu and macOS 26 Intel. A manual run is available under Actions.

```sh
uv sync --locked --extra mcp
ruff check src tests scripts
ruff format --check src tests scripts
uv run --no-sync python scripts/check.py
python scripts/sbom.py --check
```

Tests use temporary settings and synthetic responses. Windows users with the separate media runtime can pass `--video` to `scripts/check.py`. Never use real credentials, private responses or paid searches as fixtures. Keep MCP read-only. Test schema and adapter changes together.

## Before a pull request

Start a focused branch from the current base. Use a synthetic regression case to reproduce the issue, then test the affected CLI, MCP schema and WorkBuddy adapter. Describe any account writes, quota use, external programs or proxy changes. Keep personal data and binaries out of fixtures. Send sensitive reports privately following [SECURITY.md](SECURITY.md).

Contribute only work you can offer under the project terms. For every external snippet, asset, dataset or adaptation, record its origin, revision, file, terms, modifications and permissions in [the provenance record](compliance/PROVENANCE.md). Keep required notices. Flag unclear rights for review before including material in a patch. Check the email in your Git author settings before committing.

For a public release review, use a full clone with all branch and tag refs fetched. Run `python -B scripts/audit_history.py` and review any findings locally. A private author address triggers review. Avoid printing a flagged object in shared logs. Follow the [review checklist](compliance/PUBLIC_REVIEW.md) for source comparisons and outstanding decisions.

## Provider acceptance

Run `python -B scripts/acceptance.py` from a checkout to preview the public checks offline. Use `--live` for actual requests and `--report ../acceptance-01.json` for a new report. Identity checks and the paid Serper check require explicit selection with `--only`. Keep live runs separate from CI. See the [acceptance guide](docs/zh-CN/acceptance.md).

## Local release

Populate the build cache with `uv build` on a trusted machine. Keep the build dependencies pinned in `compliance/DEPENDENCY_LICENSES.json` available to uv. Run from a clean checkout with Git and uv on PATH. The commands below write to new directories.

```sh
uv run --no-sync python scripts/release.py --candidate --out dist/preflight
uv run --no-sync python scripts/smoke_wheel.py dist/preflight --offline
```

After verification, create the matching local tag once. For an existing tag, check it out first. Run `uv run --no-sync python scripts/release.py --out dist/verified` and `uv run --no-sync python scripts/smoke_wheel.py dist/verified --offline`. Omit `--offline` on the smoke check only when dependency downloads are intended. The smoke test installs a bare wheel, restores the locked MCP dependencies in the temporary environment, then installs the same wheel with the MCP extra and connects over stdio.

Review [the maintainer declaration](compliance/RIGHTS.md) and document the provenance of new material since the reviewed baseline. All four distribution formats must include the project license, copyright notice and third-party notices matching the source. Keep local avatars and external binaries out of the tree.

The release command requires a clean Git tree and checks tag identity. It exports only regular committed blobs and builds twice offline under the commit timestamp. It checks the four archives, compares SHA-256 digests and emits a package inventory, BUILD.json and SHA256SUMS.txt. Verify against a trusted copy of the manifest. Reproduction was tested with identical tools on one host. `scripts/package_source.py` requires clean HEAD. `scripts/build_workbuddy.py` alone is for development and reads working files.

Review [provenance](compliance/PROVENANCE.md) and pending [licensing checks](compliance/LICENSE_AUDIT.md) before public distribution. No upload is part of the build.
