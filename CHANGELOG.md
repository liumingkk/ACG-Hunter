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
