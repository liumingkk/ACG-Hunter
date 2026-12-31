# v2.0.0 来源记录

基于 RC4 的变更包括维护者声明、归档内许可检查、单像素测试数据生成、文档和版本元数据。与 RC4 相比未增加运行依赖，未引入新媒体素材。

## RC4 来源记录

维护者已确认其可授权贡献，详见[发布前权属记录](RIGHTS.md)。以下为各阶段的历史记录，未决事项以[最新检查表](PUBLIC_REVIEW.md)为准。

RC4 的业务变动集中在代理选择、动画分条定位和检索停止条件。下载器与视频实现未变。通过 `git diff v2.0.0-rc.3 v2.0.0-rc.4 -- src/acg_hunter/downloaders src/acg_hunter/video` 复核。补查了 10 份早期归档及项目建仓前的上游版本，证据和边界见[公开前审查](PUBLIC_REVIEW.md)。

## RC3 基线

RC3 的核对范围为 `git diff v2.0.0-rc.2.1 v2.0.0-rc.3`。提交 `830e6db` 增加验收工具，`ae1129d` 调整 Pixiv 筛选，`992ad00` 增加限流处理。联网验收报告和本机账户数据保存在仓库外。限流状态使用 Python 标准库 sqlite3，未引入第三方代码包。

| 范围 | 可核对依据 | 尚需确认 |
| --- | --- | --- |
| 核心、适配器、文档、测试 | 本地 `v2.0.0-rc.1` 来自与既有源码 ZIP 逐文件比对的 96 个文件。RC2 差异可用 `git diff v2.0.0-rc.1 v2.0.0-rc.2` 复核 | RC1 以前缺少逐次提交和贡献者签署记录。历史代码、别名表、技能说明的授权需由权利人逐项确认 |
| 分段下载 | [Ghost Downloader 3](https://github.com/XiaoYouChR/Ghost-Downloader-3/blob/main/LICENSE) 为设计参考，许可文件标为 GPL v3。检查 `downloaders/transfer.py` 等本地文件 | 归档未打包该上游项目。功能相似度和文件名检查不足以排除历史代码移植 |
| 视频处理 | [VideoDown](https://github.com/kamiertop/videodown/blob/main/LICENSE) 为流程参考，许可文件标为 PolyForm Strict 1.0.0。检查 `video/` 下的 Python 和 CJS | 暂无上游代码再许可证明。公开发布之前复核旧实现和脚本，来源不明部分隔离、替换或取得许可 |
| 媒体引擎 | `video/setup_runtime.py`、`downloaders/dmhy.py` 定位外置运行时。发行包只随附本项目的调用脚本 | 预装运行时或再分发二进制前重新核查所有内含组件 |
| 远端站点 | 检索、收藏和媒体模块调用外部服务，测试使用合成输入 | 站点内容、商标和用户资料不在代码授权范围内 |

本地审查覆盖 Git 文件清单、构建输入、依赖元数据、归档路径和常见敏感模式。RC3 阶段没有执行上游全量代码相似性比对。后续开发分支补充了[固定版本源码抽查与历史扫描](PUBLIC_REVIEW.md)。当前记录不构成完整的权属证明。
