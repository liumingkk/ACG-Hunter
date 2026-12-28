# Development

Use Python 3.11+ and uv. Run from the repository root.

```sh
uv sync --locked --extra mcp
uv run --no-sync python scripts/check.py
uvx ruff@0.17.8 check src tests scripts
uvx ruff@0.17.8 format --check src tests scripts
uv build
python scripts/build_workbuddy.py
python scripts/package_source.py
python scripts/audit.py
```

The source ZIP command requires a Git working tree. It includes non-ignored untracked files, so review `git status --short --untracked-files=all` first. The wheel and source archive are built by Hatchling. Do not publish until licensing and private-data review are complete.

Tests use isolated processes and mock account writes. Pass `--video` to scripts/check.py on a Windows machine with the separate runtime installed to exercise generated MP4 fixtures. Do not use real tokens, personal screenshots, captured pages, account IDs or paid API queries as fixtures.

Keep provider changes local to the provider. Extend the unified schema and adapters with tests. Do not add unrestricted command execution to MCP. Document network calls, stored state and permission changes.
