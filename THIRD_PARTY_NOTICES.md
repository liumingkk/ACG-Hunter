# Third-party components and review

The base CLI uses the Python standard library. The MCP extra installs the [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk) and the dependencies listed in uv.lock. Builds use Hatchling. Development uses uv and Ruff.

Optional media setup downloads separately pinned distributions of [Node.js](https://nodejs.org/), nodejs-wheel-binaries, [Mediabunny](https://mediabunny.dev/), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [yt-dlp-ejs](https://github.com/yt-dlp/ejs) and [libtorrent](https://libtorrent.org/). Preserve their respective notices when redistributing third-party packages. Runtime binaries are not included here.

ACG Hunter uses Python’s standard-library SQLite interface for local search cooldowns. The Python interpreter and its SQLite library are supplied by the host. The dependency inventory includes build tools and optional components for multiple targets. See `compliance/LICENSE_AUDIT.md` for the scope of the review and unresolved declarations.

Design references include [Ghost Downloader 3](https://github.com/XiaoYouChR/Ghost-Downloader-3) for segmented transfers and [VideoDown](https://github.com/kamiertop/videodown) for media workflows. References do not grant permission to redistribute upstream code or artwork. Review provenance, platform conditions and applicable licenses before external distribution. The Apache-2.0 grant covers original contributions within the contributors’ rights. Ghost Downloader 3 carries a [GPL v3 license file](https://github.com/XiaoYouChR/Ghost-Downloader-3/blob/main/LICENSE). VideoDown carries [PolyForm Strict 1.0.0](https://github.com/kamiertop/videodown/blob/main/LICENSE). These upstream works are outside the grant. See the source distribution under `compliance/` for the dependency inventory and open provenance checks.

## Separate runtime notices

- libtorrent 2.1.3, copyright 2003–2020 Arvid Norberg. The [source license](https://github.com/arvidn/libtorrent/blob/v2.1.3/LICENSE) has three BSD conditions. The Windows wheel metadata says BSD and does not resolve the complete license inventory for binary dependencies.
- pywin32 312 includes component notices from Mark Hammond, Greg Stein and other contributors. Consult the eight files under the installed distribution’s `dist-info/licenses`, including adodbapi, MAPIStubLibrary and Scintilla. Preserve those notices if preparing a separate distribution.

Neither distribution is bundled in ACG Hunter. Consult the original terms before redistributing any runtime.

## Reference snapshots

- XiaoYouChR/Ghost-Downloader-3 at `8459b75a3f31` was reviewed against the HTTP transfer implementation. The upstream [license](https://github.com/XiaoYouChR/Ghost-Downloader-3/blob/8459b75a3f31/LICENSE) contains GPL version 3.
- kamiertop/videodown at `041eb2c7730a` was reviewed against platform and media handling. Its root [license](https://github.com/kamiertop/videodown/blob/041eb2c7730a/LICENSE) excludes distribution and derivative works from the copyright grant. Individual components may have separate terms.

These references identify review inputs. No upstream source snapshots are included. The maintainer confirmed authorization for their own contributions, including retained portions of a personal VPN helper. The review cannot establish every historical generation step. See `compliance/RIGHTS.md` for the scope of the declaration. See `compliance/PUBLIC_REVIEW.md` in the source tree.
