# ACG Hunter

Use `--type anime` for Chinese Wikipedia animation articles and `--fail-fast` to stop a multi-source search on the first failure or miss. [Version 2.0.0](https://github.com/liumingkk/ACG-Hunter/releases/tag/v2.0.0) keeps AI-labelled Pixiv works by default. Use `--exclude-ai` to hide them. When a source throttles requests, check `retry_after_seconds` before trying again. Run `python -B scripts/acceptance.py` from the checkout to preview checks offline.

Install Python 3.11+ and run `python -m pip install ".[mcp]"` from the project root. Omit the extra for a standard-library-only CLI. Try `acgh doctor`, `acgh aliases 雷姆` or `acgh search Frieren --lang en --stage primary`. Use `acgh mcp serve` for a read-only stdio server. Adding `--personal` exposes private account reads to the client.

Windows uses the existing WorkBuddy credential names by default. Set `ACGH_VAULT=0` to disable access. Never commit account data. Media runtimes and VPN control currently target Windows x64. Only download authorized material. [Configuration](../../config.example.toml) · [Build](../../CONTRIBUTING.md) · [Chinese manual](../zh-CN/guide.md)

Back up file settings with `acgh config backup local.acgh-backup.json`. Preview with `acgh config restore local.acgh-backup.json` and add `--apply` to restore. The backup includes the proxy address and excludes credentials. [License](../../LICENSE) · [Provenance](../../compliance/PROVENANCE.md)
