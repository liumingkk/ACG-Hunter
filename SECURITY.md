# Security

Report bugs privately to the project owner. Share reproduction steps using synthetic inputs. Do not post credentials, signed URLs, API responses containing profile details, private filenames, screenshots of accounts, or database dumps.

Windows installations can reuse the current user's stored Bangumi, Pixiv and Serper credentials. Only install trusted builds. MCP personal mode grants the connecting client read access to private data. Default public tools can consume configured search quota. Avoid sending private information in search terms.

Use separate development credentials and rotate any exposed value at its provider. Remove it from all shared artifacts and history. The archive checker detects common patterns only. Manually review new files and scan Git history separately before release.

If available, use the repository Security tab to report a vulnerability privately. Otherwise contact the owner through an agreed private channel. Do not open a public issue containing reproduction secrets. For an exposed key, replace it at the provider, update the local credential store and any environment overrides, then verify that the exposed value is disabled. Removing a file from the current tree alone leaves previous revisions intact.

Run `python -B scripts/audit_history.py` from a full clone before sharing history. The scanner reports rule names and abbreviated object IDs only. Separately inspect release assets, Actions logs and externally shared transcripts. Keep review files outside the repository.

Keep settings snapshots private. They can reveal proxy addresses and change credential-store use. Only restore trusted files. The SHA-256 manifests provide integrity checks and carry no publisher signature.
