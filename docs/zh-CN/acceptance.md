# v2.0.0 真实环境验收

在项目根目录使用 Python 3.11 或更高版本。脚本从当前源码目录加载适配器，只依赖 Python 标准库。输出中的 `version` 表示核心包版本，`revision` 标明 Git 提交。v2.0.0 开发期间可据此区分基于同一发行版的多次测试。

## 先预览

```powershell
python -B scripts/acceptance.py
python -B scripts/acceptance.py --only bangumi wiki-ja
```

默认输出 `mode=plan`，只列出将执行的检查。`planned` 表示尚未运行。`--only` 指定的清单会替换默认清单，重复项只执行一次。

## 联网检查

以下命令会发出真实请求。选择符合本次授权范围的一条运行。用 `--report` 将与标准输出相同的 UTF-8 JSON 写入新文件，父目录须已存在。建议保存到仓库外。文件已存在时，脚本在发起请求前退出。

```powershell
python -B scripts/acceptance.py --live --report ../v2-public-01.json
python -B scripts/acceptance.py --live --only bangumi moegirl wiki-zh wiki-ja baike
python -B scripts/acceptance.py --live --only manga novel dmhy --timeout 45
```

| 默认项 | 查询与通过条件 |
| --- | --- |
| `bangumi` | 用日文原名搜索《葬送的芙莉莲》，要求动画类型、标题相符且链接指向 bgm.tv |
| `moegirl`、`wiki-zh`、`baike` | 用中文名查询，在各自站内匹配简繁中文、日文或英文标题 |
| `wiki-ja` | 用「水瀬いのり」检索日语维基百科声优条目，排除消歧义页 |
| `google` | 用「葬送のフリーレン 公式」查公开网页，要求前十条中出现 frieren-anime.jp 或其 www 域名和对应标题 |

默认六项分别运行，互不补位。公开检查会隔离项目账户凭据、Serper、Google CSE 和 Windows 凭据库。Google 网页要求验证时直接报告，新闻结果不计入通过。测试匹配固定样例，站点改名、结果排序变化等也可能导致未命中。

可选的 `manga`、`novel`、`dmhy` 分别查 MangaDex、成为小说家和动漫花园的公开目录。仅验证检索结果。下载、P2P 和账户写入不在脚本范围内。

## Pixiv 公开检索

下列可选检查分别用 `--include-ai` 和 `--exclude-ai` 搜索同一日文标签，不读取登录会话。

```powershell
python -B scripts/acceptance.py --live --only pixiv-illust-include pixiv-illust-exclude pixiv-manga-include pixiv-manga-exclude pixiv-novel-include pixiv-novel-exclude --report ../v2-pixiv-01.json
```

检查作品类型、筛选模式、站点及标题或标签是否匹配。`count` 是本次返回条数（每项最多 48 条），`ai_count` 是其中带 AI 标记的条数。排除模式出现已标记的作品即失败。保留模式只要求不主动过滤，当前页可能恰好没有 AI 作品。不同模式的结果由站点单独分页，不能相减推算总数。

## 单独授权的检查

```powershell
python -B scripts/acceptance.py --live --only bangumi-account pixiv-account
python -B scripts/acceptance.py --live --only serper
```

- `bangumi-account` 只读 `/v0/me` 并核验账号 ID 格式。`pixiv-account` 只读首页并将登录身份与本机会话比对。这样只能确认会话，收藏和修改权限需另测。
- `serper` 调用一次 Serper 搜索，可能消耗额度。只在明确需要验证该通道时选择。脚本不会自动重试。
- 各检查沿用项目代理设置。以上三项分别使用项目既有的凭据读取方式，环境变量优先，其次为已启用的 Windows 凭据库。命令行不接收密钥。

## 解读结果

每项在独立进程中顺序运行，超时上限默认 30 秒，可设为 1–120 秒。单项失败后继续下一项。报告记录固定用例、提供方、耗时、状态和可用的条数或 HTTP 状态码，过滤原始响应、异常详情、凭据及账户资料。

| 状态 | 含义 |
| --- | --- |
| `passed` | 命中预期样例或身份核验成功 |
| `empty`、`mismatch` | 结果为空，或未匹配目标 |
| `invalid_response` | 结构、域名或身份校验未通过 |
| `rate_limited`、`temporarily_unavailable` | 429 或带有效等待时间的 503。按 `retry_after_seconds` 等待，`cooldown=true` 表示本机已跳过请求 |
| `http_error`、`network_error`、`timeout` | HTTP 错误、网络异常或超时 |
| `verification_required`、`javascript_required`、`no_readable_results`、`unavailable` | Google 返回验证页面、依赖 JavaScript、无可读结果或通道不可用 |
| `missing_credential`、`config_error` | 缺少所选服务凭据或配置无效 |
| `worker_error`、`internal_error` | 子进程异常或未分类的内部错误 |

验收与普通查询共享[站点等待时间](guide.md#检索限流)。等待期间仍记为未通过。Serper 成功只说明该通道命中官网，Google 网页直连仍单独验收。

退出码 0 表示预览成功或所选检查全部通过，1 表示存在未通过项，2 表示参数或报告路径错误。自动化读取报告时，同时检查 `mode == "live"` 与 `summary.failed == 0`。日常 CI 执行 `scripts/check.py` 中的离线测试，真实联网验收单独启动。

## WorkBuddy 检索回归

- 先用临时目录、合成响应执行 `scripts/check.py`。确认综合查询 `--fail-fast` 的首个失败会返回 `stopped_at` 并以非零退出。MCP 的 `search_acg` 对应用 `fail_fast=true` 和 `media_type="anime"`。普通模式保留并行查证和部分成功。
- 仅 Windows 的 WorkBuddy 启动器检查继承的本机代理。WorkBuddy 任务可能分配动态端口。仅当继承的 HTTP 与 HTTPS 代理均指向无认证的同一回环端口（旧版 4818 允许单项）、未混用其他路由、系统 HTTP 和 HTTPS 指向同一代理且监听进程属于 iKuuu 内核时，启动器才调整子进程。显式 `ACGH_PROXY` 和配置文件中的 proxy 优先。不写注册表，不发网络探测请求。
- 允许公开联网时，从 WorkBuddy 插件根目录用 `python -B skills/wikipedia-research/scripts/wiki.py read "葬送的芙莉莲" --lang zh --type anime --find MADHOUSE` 核对动画分条、修订及正文。不可用漫画主条目替代动画证据。
- 真实模型需另测。明确要求“失败即停，不重试”后，检查整个会话在首次失败后是否还有工具调用。进程内停止不能约束客户端重新启动另一个进程。
