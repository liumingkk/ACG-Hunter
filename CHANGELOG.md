# 2.0.0 — 2027-01-01

- Install the standalone CLI from a local wheel or use the WorkBuddy bundle with eight skills. The optional MCP server exposes read-only tools.
- Search across ACGN sources with character aliases, Chinese animation article selection and optional fail-fast behavior. Pixiv searches can include or exclude AI-labelled works.
- Manage Bangumi collections and progress, Pixiv bookmarks and authorized downloads. Media runtimes remain separate.
- Since RC4, record the maintainer’s contribution statement, validate license and notice files across all four packages, exclude local avatar folders and generate the test image fixture locally.
- Verify downloads against SHA256SUMS.txt. BUILD.json identifies the source commit. The SPDX inventory covers project dependencies and optional components.

# RC4 (2.0.0rc4) — 2026-12-31

- Resolve dynamic WorkBuddy loopback proxies before lookup when Windows and the iKuuu listener agree. Preserve explicit settings.
- Prefer animation articles on Chinese Wikipedia. Report uncertain matches, preserve page IDs and verify revisions.
- Add sequential fail-fast search across the CLI, MCP and WorkBuddy, with explicit partial results and stop reasons.
- Add repository history checks, pre-Git source review, contribution templates and expanded third-party evidence. Public distribution remains under review.

# RC3 (2.0.0rc3) — 2026-12-30

- Added an offline preview and opt-in acceptance checks for public catalogues, account identity and Serper. Reports omit credentials and raw responses.
- Added explicit Pixiv search switches for illustrations, manga and novels. The default keeps AI-labelled works. Use `--exclude-ai` or the existing `--no-ai` to omit them.
- Public searches now share per-host cooldowns across processes. HTTP 429 and HTTP 503 with a valid Retry-After report the remaining wait. Other sources can still return results.
- Direct Google web search may require JavaScript. Serper is checked separately and can consume quota.
- Refreshed the SPDX inventory without changing dependency versions. See `compliance/LICENSE_AUDIT.md` for outstanding distribution checks.

# RC2.1 (2.0.0rc2.post1)

- Serialized SQLite state reads across range workers. Pause and cancel now take effect through final file validation. A failed publication rolls back the pending saved state.
- Exercised the book command on temporary paths with aliases. Verified the original interruption, retained checkpoint and resumed file hash.
- Added coverage for active pause, resume, cancellation, corrupt checkpoints, file conflicts and simultaneous worker checks.
- Updated checkout and setup-python to v7. The macOS jobs use Intel runners after ARM64 capacity issues.

# 2.0.0rc2

- Selected Apache-2.0 for authorized original work. Added notices, an SPDX 2.3 inventory and an explicit list of provenance questions.
- Derived all package versions from one source. Built twice from committed Git blobs with a matching release tag and compared archive checksums.
- Added an isolated wheel and MCP smoke check, stricter archive auditing and portable configuration backup with preview and rollback.
- Kept the eight WorkBuddy skills and the existing public and personal MCP tool sets.

# 2.0.0rc1

- Extracted eight WorkBuddy skills into a Python package with an independent CLI and optional read-only MCP server.
- Consolidated Windows credential handling, configuration and character aliases.
- Added normalized search results, an HTTPS book queue, integration templates, offline regression tests and release checks.
- Retained compatibility with existing Windows runtime and credential locations. The local iKuuu executable now requires explicit configuration. No automatic re-registration or account migration.
