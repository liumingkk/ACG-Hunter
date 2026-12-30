# 操作指南

## 配置与迁移

1. 先执行 `acgh doctor`。它报告组件文件和环境，不测试凭据或外部网络。`acgh video doctor` 和 `acgh dmhy engine` 才会实际启动隔离进程检测依赖。
2. 默认数据目录在 Windows 为 `%LOCALAPPDATA%\WorkBuddy\acg-hunter`，其他平台为 `$XDG_DATA_HOME/acg-hunter` 或 `~/.local/share/acg-hunter`。可以用绝对路径 `ACGH_HOME` 自定义。旧安装的 Pixiv 本地喜欢清单和可选运行时沿用同一目录。
3. [配置模板](../../config.example.toml) 复制为数据目录内的 `config.toml`，或显式设置 `ACGH_CONFIG`。环境变量优先。`ACGH_PROXY` 支持 system、direct、无用户名密码的 http://host:port。仅影响当前进程的 HTTP(S) 请求。BT 和 VPN 客户端独立工作，HTTP 代理不会自动代理 P2P。iKuuu 自动启动须配置 `IKUUU_EXE`，端口可用 `IKUUU_PORT` 覆盖。
4. [环境变量清单](../../.env.example) 仅作参考，不会自动加载工作目录里的密钥文件。Windows 上的凭据使用旧版三个独立条目。环境变量优先于已存凭据。`ACGH_VAULT=0` 可禁用系统凭据。如果要完全隔离，还需指定新的 ACGH_HOME、移除相关环境变量并检查代理。
5. 维护项目内的虚拟环境可用 `python scripts/manage.py install --mcp`、`repair --mcp`、`doctor` 和 `uninstall`。卸载只移除该虚拟环境里的 acg-hunter 包，保留依赖、账户和用户数据。uv 环境请用 uv 自己维护。

## 检索限流

公开检索收到 HTTP 429 后，该站点按 `Retry-After` 指定的秒数或日期暂停。缺失或格式无效时等待 60 秒，零或已过期的时间至少等待 1 秒。HTTP 503 仅在带有效等待时间时暂停。等待期间请求立即返回，程序不会自动重试。时间到了可以重新查询。

- `rate_limited` 表示 429，`temporarily_unavailable` 表示带等待时间的 503。查看 `retry_after_seconds` 获取剩余秒数。原始结果的 `cooldown=true` 表示本次由本机拦下，未向该站发送请求。
- `acgh search` 和 MCP 的 `search_acg` 按来源列出等待秒数。其他来源有可用候选时返回 `partial`。官网搜索遇到限流时，本轮跳过同通道的 Google 补查。配置 Serper 后，官网检索和视频站点搜索共享它的等待时间。
- 限流按请求主机名区分。Google 网页、Serper 和不同语言的维基百科分别计时。公开 Bangumi、萌娘百科、百度百科、Pixiv、MangaDex、成为小说家和动漫花园也遵守此规则。已发出的并发请求不会被撤回。
- 同一数据目录下的命令、验收进程和客户端通过 `search-limits.sqlite3` 共享主机名、截止时间和状态码。数据库不可写时仅保留进程内的保护。此规则不自动重放账户操作或文件下载。

## 账户

在 Windows 本机交互终端运行 `acgh bangumi-login` 或 `acgh pixiv-login`。不要发送令牌或 Cookie 到聊天、工单或命令行。非 Windows 可用可信的密钥管理工具注入环境变量。切勿将登录会话用于第三方账户。

```text
acgh bangumi profile --mine
acgh bangumi watching --limit 5
acgh pixiv status
acgh pixiv bookmarks art --visibility private
acgh pixiv favorites list
```

[Bangumi 个人操作](../../integrations/workbuddy/skills/bangumi-api/references/personal.md)和[Pixiv 指南](../../integrations/workbuddy/skills/pixiv/SKILL.md)沿用 WorkBuddy 启动命令。CLI 中把脚本前缀换成 `acgh bangumi` 或 `acgh pixiv`。先预览再提交，保留账户和作品核验。点赞不可撤回。本地喜欢清单按系统用户存储，不是站内点赞历史。

## 下载和恢复

`acgh download` 当前管理静态 HTTPS 书籍直链。先检查授权、目标和预览。链接不得带查询参数、用户信息或片段。持久化队列会在本机记录 URL 和保存目录，不要加入带有私密路径或令牌的链接。

```powershell
acgh books file $url --name book.pdf
acgh download add $url --dest $folder --name book.pdf
acgh download list
acgh download run 1 --authorized
acgh download pause 1
acgh download resume 1 --authorized
acgh download cancel 1
```

替换示例中的 1 为实际任务 ID。运行是前台操作，另一个终端可以申请暂停或取消。网络阻塞期间需等下一次读写检查。暂停后等待进程退出再恢复。分段下载依赖 Range 和稳定版本标记，条件不足时重新单连接下载。取消保留暂存分段，不删除用户文件。取消后该任务不能恢复。暂停或失败后，使用 `acgh download resume 1 --authorized` 恢复，把 1 换成实际任务 ID。已完成的分段通过校验后复用，损坏的分段会重新下载。文件校验期间仍可暂停或取消，交付完成后任务关闭。支持 PDF、EPUB、CBZ、ZIP 和 TXT，单文件上限 2 GiB。

视频在具备 pip 的 Windows x64 Python 中用 `acgh video-install` 安装隔离依赖。`acgh video preview $url --check` 不保存文件。保存前确认用户授权和目录。BT 依赖恢复方法见[动漫花园指南](../../integrations/workbuddy/skills/book-download/references/dmhy.md)，自定义数据目录时同步更改安装位置。BT 会向节点暴露出口地址并可能上传分片。

## MCP

默认七个工具提供环境检查、角色别名、综合搜索、Bangumi 搜索、Pixiv 搜索、视频搜索和动漫花园搜索。`acgh mcp serve --personal` 额外开放在看进度、Pixiv 公开或私密收藏两个只读工具，仅供可信客户端。MCP 不提供本地文件写入、账户修改、命令执行或任意地址请求。客户端能看到所有返回数据，查询可能调用第三方搜索服务。

## 备份与恢复

```powershell
acgh config backup .\mine.acgh-backup.json
acgh config restore .\mine.acgh-backup.json
acgh config restore .\mine.acgh-backup.json --apply
```

备份只读取 `ACGH_CONFIG` 指定的文件或默认数据目录中的 `config.toml`，仅保存 proxy、vault、limit 三项。缺文件时导出默认值。命令不会导出环境覆盖、令牌、注释、数据库、下载队列或运行时，也不会覆盖已存在的备份。代理地址可能暴露内网信息，请将备份留在仓库外。

恢复默认预览。只对自己信任的备份使用 `--apply`。覆盖已有设置前会生成可再次 restore 的回退文件，路径见 `rollback`。新配置使用原子替换，原注释和排版不会保留。无效配置会中止操作，请先单独保留并移开损坏文件。校验值只检查内容完整性。恢复后环境变量仍有优先权。
