# 公开前审查记录

## v2.0.0 准备阶段

[维护者声明与审查结论](RIGHTS.md)已记录。对本项目可授权的源码和四种不含外部运行时的归档，未发现已明确需要替换的第三方片段。下方历次意见保留当时的判断，当前状态以文末检查表为准。

## RC4 增补

2026-12-31 复查本机保存的 10 份 1.3.1 至 1.10.0 插件 ZIP。只读取两个下载技能的源码，未执行历史代码或将归档加入仓库。1.7.0 首次出现 3 个图书下载脚本，1.8.0 增至 5 个，1.9.0 与 1.10.0 均包含 11 个图书和视频脚本。合并去重后有 13 份非空源码，未遇到 Python 解析失败。版本和归档时间可辅助判断先后，无法验证原作者身份。

用 `python -B scripts/review_legacy.py LEGACY_DIR ghost.zip video-early.zip video.zip` 复查。除下列两个基线快照外，还检查了 [VideoDown 3575bfe](https://github.com/kamiertop/videodown/tree/3575bfea7c76)，其提交早于首份本地视频归档。与 041eb2c 之间仅 go.mod 和 go.sum 不同。使用相同的 git archive 方法生成早期 ZIP。

- 两个项目均未命中整文件或连续八行相同代码。对 Ghost Downloader 3 的 Python 源码另做函数结构筛查，忽略函数名、局部名称、参数名、文档字符串和常量取值，比较至少 60 个 AST 节点的函数。本地 74 个去重结构无命中。Go 与 CJS 没有参加 Python 结构比较。
- 同一方法对本项目 1.10 和 RC1 做正向对照，transfer.py 有 12/17、platforms.py 有 9/10 个结构延续，mux.cjs 有 52 个相同八行窗口。证明能够识别部分历史延续。对照上游的 HttpSubworker、Go 下载任务及 YouTube 提取器，现有 Python 分块检查点、独立 yt-dlp 进程和 Mediabunny 封装路径不同。未发现可定位的上游复制片段，本次未改写下载模块。
- 仍无法排除跨语言移植、早期未保存的片段或其他素材权属问题。本阶段保留的疑问及后续处理见文首权属记录。旧版 ZIP 仅用于本地复核，禁止随发行包上传。

## 初次审查

**初审时暂缓公开，后续以维护者声明和发行验收为准。** 本轮覆盖 RC1 至修复提交 `58b0d39` 的本地全部可达历史，包括诊断分支。RC1 以前缺少逐次提交和最初参考的上游版本。现有证据适合定位复核范围，无法单独证明完整权属。

## 历史和凭据

- 本地仓库为完整克隆。核对远端分支和标签后，首次扫描包含 10 个提交、3 个附注标签对象、206 个文件对象、117 条不同路径。第四个标签为轻量标签。提交和附注标签的邮箱均属于脱敏域。
- 首次命中 6 个历史文件对象，均是三个测试文件中的固定无效代理或网址。逐一核实后，例外仅匹配指定测试路径中的一处完整样例。跨路径复用、出现两次或示例内容变化仍报告。复扫未发现其余规则命中。
- 工具检查路径、引用名、提交和标签元数据、可达文件内容。输出只含计数、规则和对象短 ID 或序号。模式扫描可能漏掉未知格式、编码或压缩内容。不可达对象、平台日志、附件、旧备份、聊天记录与本机安装不在扫描范围内。
- 发布前重新获取全部分支和标签，确认远程引用已同步，在完整克隆运行 `python -B scripts/audit_history.py`。非零退出需人工查明原因。检查托管平台的运行日志、构建产物和发行附件。所有已在外部明文分享的密钥需在服务商处轮换，再核对凭据库和环境覆盖值。切勿把真实值写入测试或审查记录。

## 参考实现核对

| 上游固定快照 | 检查范围 | 本地实现与证据 |
| --- | --- | --- |
| [Ghost Downloader 3](https://github.com/XiaoYouChR/Ghost-Downloader-3/tree/8459b75a3f31) · [GPL v3 文本](https://github.com/XiaoYouChR/Ghost-Downloader-3/blob/8459b75a3f31/LICENSE) | 475 份不同的非空源码，重点抽查 `features/http_pack/task.py` 中的 HTTP 分段任务 | `downloaders/transfer.py` 使用标准库 Range 探测、分块检查点和合并发布，`queue.py` 管理 SQLite 队列。上游采用 HttpSubworker 等任务对象。仍需追溯 RC1 前分段、重试和续传代码来源。 |
| [VideoDown](https://github.com/kamiertop/videodown/tree/041eb2c7730a) · [PolyForm Strict 1.0.0](https://github.com/kamiertop/videodown/blob/041eb2c7730a/LICENSE) | 284 份不同的非空源码，检查 Go 平台下载模块和 YouTube 目录 | `video/platforms.py` 处理站点请求，`yt_extract.py.worker` 调用外置提取器，`mux.cjs` 调用 Mediabunny。根许可排除分发、修改及基于该软件创作新作品的授权。逐项核对接口映射、错误分支和转换逻辑的形成过程，另查内含组件条款。 |

以 `58b0d39` 为基线，比较本地全部引用在 src、tests、integrations、scripts 下的 124 份非空历史代码对象，包含 Python、worker 和 CJS。两组均未发现完全相同的文件或连续 8 行规范化相同的代码。规范化只删除空白，跳过不足 3 字节的行。注释会参与比较。不同语言的移植、变量改名、短片段、未取到的历史版本以及资源文件都可能漏检。无法据此证明独立创作，也没有依据将某个模块直接认定为复制品。

### 复查方法

仅在仓库外放置上游克隆及归档。核实克隆来源和提交，使用 Git 生成带提交注释的 ZIP。示例从项目根目录运行。工具只读源码，不安装或执行上游程序。当前分支新增审查工具后，本地对象数会随提交增长。

```sh
git -C ../Ghost-Downloader-3 archive --format=zip --output=../ghost.zip 8459b75a3f31 -- LICENSE '*.py' '*.kt' '*.ts'
git -C ../videodown archive --format=zip --output=../video.zip 041eb2c7730a -- LICENSE '*.go' '*.js' '*.cjs'
python -B scripts/compare_sources.py ../ghost.zip ../video.zip
```

## v2.0.0 发布检查

- [x] 记录维护者确认、参考项目、VPN 技能、角色别名、历史资料与图像排除范围。
- [x] 复核 pywin32、libtorrent 及其他外置组件的分发边界。三份法律文件已在 RC4 四种归档中核验。
- [x] 检查 RC4 本地可达历史。未重写历史。机器扫描不涵盖所有手工混淆或外部存储。
- [x] 维护者已确认重置旧凭据。审阅可读取的历史任务日志与附件清单，服务端未返回的日志不计作已核验。
- 最终提交以 [Actions](https://github.com/liumingkk/ACG-Hunter/actions) 的六环境结果及 [Release](https://github.com/liumingkk/ACG-Hunter/releases/tag/v2.0.0) 的构建记录为准。维护者已授权在四个归档、SBOM 和清洁安装均验收通过后公开仓库并发布 GitHub Release。
