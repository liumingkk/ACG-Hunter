# ACG Hunter · 次元猎手

[English](docs/en/README.md) · [日本語](docs/ja/README.md) · [操作指南](docs/zh-CN/guide.md) · [架构](docs/architecture.md) · [安全说明](SECURITY.md)

**[v2.0.0 正式版](https://github.com/liumingkk/ACG-Hunter/releases/tag/v2.0.0)** 支持终端、MCP 和 WorkBuddy。公开检索直接请求后端，无需启动浏览器。查中文电视动画用 `--type anime` 优先定位动画分条。指定 `--fail-fast` 后，综合查询串行执行，在首次失败或未命中时停止。用法和边界见[验收指南](docs/zh-CN/acceptance.md)和[公开前审查](compliance/PUBLIC_REVIEW.md)。

## 下载安装

从 [GitHub Releases](https://github.com/liumingkk/ACG-Hunter/releases/tag/v2.0.0) 选择一个入口。需要核对文件时，用 `SHA256SUMS.txt` 检查对应的 SHA-256。

| 使用场景 | 选择的文件 |
| --- | --- |
| 本地终端和 MCP | 下载 `acg_hunter-2.0.0-py3-none-any.whl`，在虚拟环境运行 `python -m pip install ./acg_hunter-2.0.0-py3-none-any.whl` |
| WorkBuddy | 使用 `acg-hunter-workbuddy-2.0.0.zip`，保留顶层插件目录和隐藏清单 |
| 源码安装或开发 | 解压 `ACG-Hunter-2.0.0-source.zip`，按下文操作 |

WorkBuddy 包与源码包在 Windows 上请解压到不同目录。发布附件不包含个人头像、凭据、VPN 客户端或可选媒体运行时。

## 五分钟上手

需要 Python 3.11 或更高版本。Windows 可以双击 `install.cmd` 安装到项目独立的 `.venv`，然后从项目根目录运行以下命令。

```powershell
.\acgh.cmd doctor
.\acgh.cmd aliases 雷姆
.\acgh.cmd search 水瀬いのり --kind seiyu --stage primary --limit 3
.\acgh.cmd pixiv search manga 葬送のフリーレン --include-ai --limit 3
```

在其他系统上或使用自己的虚拟环境时，可用 `python -m pip install .` 安装基础 CLI。要启用 MCP，请用 `python -m pip install ".[mcp]"`。基础检索只依赖 Python 标准库。开发者可使用 `uv sync --locked --extra mcp` 和 `uv run --no-sync acgh doctor`。

### 选择入口

| 目标 | 示例 |
| --- | --- |
| 按官网、Bangumi 和萌娘、维基和百度的顺序检索 | `acgh search 葬送のフリーレン --type anime --zh-term 葬送的芙莉莲` |
| 确认同名角色所属作品 | `acgh character 雷姆 --subject-id 140001 --work Re:从零开始的异世界生活` |
| 查看各来源原始候选及部分失败信息 | `acgh search-raw 水瀬いのり --kind seiyu` |
| 查放送表或本人在看 | `acgh bangumi calendar` 或 `acgh bangumi watching` |
| 查画师和小说 | `acgh pixiv search novel フリーレン --language ja` |
| 搜书和动漫花园 | `acgh books search manga 葬送的芙莉莲 --files` 或 `acgh dmhy search 葬送 --kind anime` |
| 筛选三站 ACG 视频 | `acgh video search 动漫绘画教程 --site all` |
| 查看下载队列 | `acgh download list` |
| 仅检查 iKuuu 本机进程和端口 | `acgh vpn-status --local` |
| 运行公开查询 MCP | `acgh mcp serve` |

`acgh --help` 列出各入口。`acgh search` 按来源返回统一的候选字段并按链接去重。候选不代表已核实结论。Google 路径可能使用已配置的 Serper 额度，`--stage primary` 仅查询 Bangumi 和萌娘百科。

Pixiv 搜索插画（`illust`）、漫画（`manga`）、小说（`novel`）时，`--include-ai` 保留 AI 和其他作品（默认），`--exclude-ai` 或旧参数 `--no-ai` 排除平台已标记的 AI 作品。MCP 的 `search_pixiv` 和 Python 的 `pixiv_search` 都用布尔参数 `no_ai`，设为假时保留，设为真时排除。结果的 `ai_filter` 显示本次选择。未标记的作品仍可能用过 AI。

本地配置可用 `acgh config backup mine.acgh-backup.json` 备份。恢复前先用 `acgh config restore mine.acgh-backup.json` 预览。见[配置指南](docs/zh-CN/guide.md)。

## 联网验收

Google 网页直连可能要求 JavaScript。配置 Serper 可独立检索官网，可能消耗额度。遇到限流时，查看 [剩余等待时间](docs/zh-CN/guide.md#检索限流)，其他可用来源仍会返回候选。

在源码根目录运行 `python -B scripts/acceptance.py` 预览公开数据源检查。联网执行、可选账户身份检查、Serper 额度及 JSON 报告见[真实环境验收指南](docs/zh-CN/acceptance.md)。

## 客户端与发布

- [WorkBuddy](integrations/workbuddy/) 使用 `python scripts/build_workbuddy.py` 生成的 ZIP，其中包含独立运行所需的核心代码和旧命令入口。源码模板目录不可单独安装。仓库未包含个人头像或账户数据。
- [Codex](integrations/codex/config.example.toml) 和 [Claude Desktop](integrations/claude/claude_desktop_config.example.json) 提供配置样例。如果客户端不能解析 `acgh`，将 command 改为虚拟环境内可执行文件的绝对路径。保留现有客户端设置。
- [贡献与构建](CONTRIBUTING.md) · [版本记录](CHANGELOG.md) · [第三方组件](THIRD_PARTY_NOTICES.md)

## 当前边界

默认仅公开查询。个人功能使用本机授权。Windows 兼容既有 WorkBuddy 凭据和运行时，隔离方法见操作指南。账号修改、发布及下载应由本人明确授权。仅保存自己有权保存的资源。

视频依赖和 BT 引擎的自动适配面向 Windows x64。视频使用 Mediabunny 复制音视频轨道，不依赖 FFmpeg。iKuuu 客户端控制和系统凭据管理器仅支持 Windows。跨平台测试已写入 CI，其他系统上的实际兼容性以运行结果为准。

可授权的原创代码采用 [Apache-2.0](LICENSE)。见[许可审查](compliance/LICENSE_AUDIT.md)、[来源记录](compliance/PROVENANCE.md)和[软件物料清单](compliance/SBOM.spdx.json)。维护者确认与分发范围见[权属记录](compliance/RIGHTS.md)。
