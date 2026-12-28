# Third-party components and review

The base CLI uses the Python standard library. The MCP extra installs the [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk) and the dependencies listed in uv.lock. Builds use Hatchling. Development uses uv and Ruff.

Optional media setup downloads separately pinned distributions of [Node.js](https://nodejs.org/), nodejs-wheel-binaries, [Mediabunny](https://mediabunny.dev/), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [yt-dlp-ejs](https://github.com/yt-dlp/ejs) and [libtorrent](https://libtorrent.org/). Preserve their respective notices when redistributing third-party packages. Runtime binaries are not included here.

Design references include [Ghost Downloader 3](https://github.com/XiaoYouChR/Ghost-Downloader-3) for segmented transfers and [VideoDown](https://github.com/kamiertop/videodown) for media workflows. References do not grant permission to redistribute upstream code or artwork. Review provenance, platform conditions and applicable licenses before external distribution. No project-wide license has been selected for this candidate.
