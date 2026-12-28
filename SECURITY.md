# Security

Report bugs privately to the project owner. Share reproduction steps using synthetic inputs. Do not post credentials, signed URLs, API responses containing profile details, private filenames, screenshots of accounts, or database dumps.

Windows installations can reuse the current user's stored Bangumi, Pixiv and Serper credentials. Only install trusted builds. MCP personal mode grants the connecting client read access to private data. Default public tools can consume configured search quota. Avoid sending private information in search terms.

Use separate development credentials and rotate any exposed value at its provider. Remove it from all shared artifacts and history. The archive checker detects common patterns only. Manually review new files and scan Git history separately before release.

Keep settings snapshots private. They can reveal proxy addresses and change credential-store use. Only restore trusted files. The SHA-256 manifests provide integrity checks and carry no publisher signature.
