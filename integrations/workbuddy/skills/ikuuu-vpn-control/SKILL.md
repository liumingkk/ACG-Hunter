---
name: ikuuu-vpn-control
description: 检查本机 Windows iKuuu VPN 客户端、内核、代理端口和出口地区，按需启动客户端，让命令行走代理，或按用户授权通过界面切换节点。在用户要求使用 iKuuu、站点连接失败或需要特定出口地区时使用。
---

# iKuuu VPN 控制

使用本机 Python 3.11 以上和 Windows 自带命令。以下 PowerShell 命令以本技能目录为起点，其他目录请使用脚本绝对路径。按需执行对应命令。

```powershell
python -B .\scripts\vpn_status.py --local
python -B .\scripts\vpn_status.py
python -B .\scripts\vpn_ensure.py --timeout 90
python -B .\scripts\vpn_proxy.py -- curl.exe -fsS --max-time 15 https://example.com/
```

## 判读状态

先查状态，已满足需求就保持原样。`--local` 仅检查进程和端口归属，`connected=null`，退出码 0 表示代理由 iKuuu 内核监听。完整检查通过该代理用 HTTPS 查询出口，依次尝试 ipwho.is、api.country.is、api.ipify.org，成功即停。仅在需要时向用户显示完整 IP。

| `reason` | 含义与处理 |
|---|---|
| `verified` | 已验证出口，退出码 0。仅当 `exit.country_code` 符合目标地区时才报告地区成功，缺失时只能确认 IP |
| `core_not_running` / `port_not_listening` | 需要连接时执行 `vpn_ensure.py`，启动或等待客户端。已打开但未连接时检查界面，登录由用户完成 |
| `port_owner_mismatch` | 端口被其他进程占用，核对客户端设置，勿把请求发往未知进程 |
| `exit_unverified` | 本机监听正常但出口查询未成功，检查目标网络和客户端状态。不要据此反复启动、换节点或报告已断线 |
| `check_failed` | 按 `error` 排查配置和系统命令 |

通过 `IKUUU_EXE` 指定应用程序，内核为 `iKuuuVPNCore.exe`。优先检查 Windows 已启用的本地 HTTP 代理并核对内核 PID，再检查历史默认端口 `127.0.0.1:12017`。路径或端口变更时，按客户端实际设置在当前进程指定 `IKUUU_EXE`、`IKUUU_PORT`。`proxy_socks5` 是同端口的候选地址，脚本仅验证 HTTP CONNECT。

## 命令行与节点

- `vpn_proxy.py` 不带命令时显示代理环境变量。带命令时仅给子进程设置 HTTP、HTTPS、ALL_PROXY 和回环例外，保留子命令退出码。只对读取这些变量的工具有效。Edge 使用自身网络设置，切勿据此声称 Edge 一定走了该节点。
- 需要切换节点时，先确认用户已授权目标地区及相关流量费用。以客户端当前显示的名称、倍率和可用性为准。在 iKuuuVPN 窗口选择节点并连接，运行完整状态检查复核出口。缺少界面工具时说明限制，不声称操作成功。
- 不手动修改 Windows 代理、DNS、客户端内部端口，不终止帮助服务。任务结束保留连接，除非用户要求断开。
