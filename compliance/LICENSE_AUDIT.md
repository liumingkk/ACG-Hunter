# v2.0.0 许可与依赖范围

正式版沿用 RC4 的 42 条外部组件记录。项目版本和 SBOM 已更新，外部运行时的分发边界保持不变。详见[维护者声明](RIGHTS.md)。

## RC4 审查记录

RC4 未变更依赖版本。2026-12-31 核对了本机安装的两项分发物，补充 [42 项依赖记录](DEPENDENCY_LICENSES.json) 和 SBOM 的证据字段。仅对本项目源码、适配器和安装包作发行判断。外部运行时不进入四个归档。

- libtorrent 2.1.3 的 [上游许可](https://github.com/arvidn/libtorrent/blob/v2.1.3/LICENSE) 包含保留版权、二进制文档声明和禁止背书三项 BSD 条件。上游源码按 BSD-3-Clause 记录。本机 CPython 3.12 wheel 元数据只写 BSD，无法由此确认全部静态链接组件，包级 SPDX 仍保留 NOASSERTION。
- pywin32 312 的 METADATA 标注 PSF，并列出 8 份组件文件。核对了 adodbapi、com、MAPIStubLibrary、isapi、pythonwin、idle、Scintilla 和 win32 的声明。包括 LGPL 2.1 文本、MIT 和不同的版权声明，不能以 PSF 一项覆盖整个 wheel。保留全部文件，单独分发这些二进制前须复核各组件义务。
- 上述结论不授权再分发外部软件。构建流程按归档内容拒绝常见本机二进制及嵌套安装包，新增运行时须单独审查。

## RC3 基线

后续检查见[公开前审查](PUBLIC_REVIEW.md)。

项目权利人选择 [Apache-2.0](../LICENSE) 用于可授权的原创部分。第三方组件仍保留各自条款。同步核对 [NOTICE](../NOTICE)、[第三方说明](../THIRD_PARTY_NOTICES.md) 和[来源记录](PROVENANCE.md)。

[清单](DEPENDENCY_LICENSES.json) 固定名称、版本、分组和上游声明。核对时间为 2026-12-30（北京时间）。[SPDX 2.3](SBOM.spdx.json) 记录本项目及以下依赖，按包列出，无文件级分析。它覆盖多个目标环境，单台机器通常只安装其中一部分。

与 RC2.1 比较，`pyproject.toml`、`uv.lock` 和 42 条依赖记录的版本均未变化。核对依据如下。

- MCP 共 31 条锁定记录，按 `uv.lock` 逐项核对。两个 rpds-py 版本来自不同目标环境。2026.9.1 的 CPython 3.11 macOS x86_64 wheel 经锁文件 SHA-256 核验后读取 METADATA，声明为 MIT。其余 30 条核对了本机对应版本的分发元数据。
- 可选媒体运行时共 5 项。依据安装包元数据、Node.js wheel 的 MIT 分类和 Mediabunny 随包许可。Node.js 二进制内含组件有额外声明。
- 构建环境共 6 项，核对了对应版本的分发元数据及 trove-classifiers 随包许可。Python、操作系统、Git、uv、Ruff 等宿主工具未纳入包级依赖图。
- pywin32 的 PSF、libtorrent 的 BSD 缺少精确版本标识。pywin32 312 附带多份分组件许可，本机 libtorrent 2.1.3 的分发元数据目录未附独立许可文本。保留原文并将 SPDX 声明设为 NOASSERTION。所有组件的最终许可结论保留 NOASSERTION。

升级时复核元数据，更新清单及 `scripts/sbom.py` 的创建时间，运行 `python scripts/sbom.py` 和 `python scripts/sbom.py --check`。后续处理见[权属记录](RIGHTS.md)和本文件的 RC4 部分。
