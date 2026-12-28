# Architecture

- `api.py` owns normalized catalogue search. Each candidate has source, title, URL, optional ID and summary. The first URL wins after fragment removal. The response preserves per-source outcomes and marks partial failures. Detailed evidence remains available through `search-raw`.
- `research/lookup.py` orchestrates official search, primary and secondary pairs, and fallback. `normalization/characters.py` indexes aliases by Bangumi character ID. When a work ID is supplied, its character list constrains the match.
- `providers/` contains the Bangumi, Pixiv and encyclopedia clients. Account operations remain explicit CLI invocations. `core/credentials.py` owns OS credential access. `core/config.py` scopes data, proxy and configuration to the current user.
- `downloaders/` contains book catalogue clients, HTTP checkpoints, the SQLite queue and DMHY. `video/` contains search, classification and MP4 handling. Separate Python workers load pinned, optional media dependencies in isolated subprocesses.
- `cli.py` maps commands to package functions. `mcp/server.py` exposes a fixed read-only subset. The WorkBuddy build generates adapters at legacy paths and includes the core once. The installed Python library does not import WorkBuddy.
- Runtime state, logs, credentials, personal artwork and third-party executables are excluded from distribution. Tests use synthetic data. Run live checks separately from CI.
