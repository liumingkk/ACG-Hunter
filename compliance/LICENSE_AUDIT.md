# RC3 许可与依赖范围

后续检查见[公开前审查](PUBLIC_REVIEW.md)。

项目权利人选择 [Apache-2.0](../LICENSE) 用于可授权的原创部分。第三方组件仍保留各自条款。同步核对 [NOTICE](../NOTICE)、[第三方说明](../THIRD_PARTY_NOTICES.md) 和[来源记录](PROVENANCE.md)。

[清单](DEPENDENCY_LICENSES.json) 固定名称、版本、分组和上游声明。核对时间为 2026-12-30（北京时间）。[SPDX 2.3](SBOM.spdx.json) 记录本项目及以下依赖，按包列出，无文件级分析。它覆盖多个目标环境，单台机器通常只安装其中一部分。

与 RC2.1 比较，`pyproject.toml`、`uv.lock` 和 42 条依赖记录的版本均未变化。核对依据如下。

- MCP 共 31 条锁定记录，按 `uv.lock` 逐项核对。两个 rpds-py 版本来自不同目标环境。2026.9.1 的 CPython 3.11 macOS x86_64 wheel 经锁文件 SHA-256 核验后读取 METADATA，声明为 MIT。其余 30 条核对了本机对应版本的分发元数据。
- 可选媒体运行时共 5 项。依据安装包元数据、Node.js wheel 的 MIT 分类和 Mediabunny 随包许可。Node.js 二进制内含组件有额外声明。
- 构建环境共 6 项，核对了对应版本的分发元数据及 trove-classifiers 随包许可。Python、操作系统、Git、uv、Ruff 等宿主工具未纳入包级依赖图。
- pywin32 的 PSF、libtorrent 的 BSD 缺少精确版本标识。pywin32 312 附带多份分组件许可，本机 libtorrent 2.1.3 的分发元数据目录未附独立许可文本。保留原文并将 SPDX 声明设为 NOASSERTION。所有组件的最终许可结论保留 NOASSERTION。

升级时复核元数据，更新清单及 `scripts/sbom.py` 的创建时间，运行 `python scripts/sbom.py` 和 `python scripts/sbom.py --check`。公开前补齐历史权属核查、含糊的许可证版本及二进制再分发审查。
