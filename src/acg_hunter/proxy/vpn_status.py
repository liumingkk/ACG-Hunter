#!/usr/bin/env python3
"""检查 Windows 上的 iKuuu 进程、监听端口归属及经代理验证的出口。"""

import argparse
import csv
import http.client
import ipaddress
import json
import os
import re
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

GUI_EXE = "iKuuuVPN.exe"
CORE_EXE = "iKuuuVPNCore.exe"
HOST = "127.0.0.1"
DEFAULT_PORT = 12017


def system_output(name, *args):
    exe = Path(os.environ["SystemRoot"]) / "System32" / name
    # 只匹配 ASCII 进程名、地址和 PID，忽略本地代码页的表头。
    return (
        subprocess.check_output(
            [str(exe), *args],
            timeout=5,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        .decode("ascii", "replace")
        .splitlines()
    )


def configured_ports():
    """优先采用显式端口，否则检查系统回环 HTTP 代理及历史默认端口。"""
    if "IKUUU_PORT" in os.environ:
        value = os.environ["IKUUU_PORT"]
        if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= 65535:
            raise ValueError("IKUUU_PORT 必须是 1 到 65535 的整数")
        return [int(value)]
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as reg:
            if winreg.QueryValueEx(reg, "ProxyEnable")[0]:
                server = winreg.QueryValueEx(reg, "ProxyServer")[0]
                match = re.search(
                    r"(?:^|;)\s*(?:http=)?(?:http://)?(?:127\.0\.0\.1|localhost):(\d{1,5})(?:;|$)",
                    server,
                    re.I,
                )
                if match and 1 <= int(match[1]) <= 65535:
                    return list(dict.fromkeys([int(match[1]), DEFAULT_PORT]))
    except OSError:
        pass
    return [DEFAULT_PORT]


def local_status():
    if sys.platform != "win32":
        raise OSError("需要 Windows 和 iKuuu VPN 客户端")
    rows = csv.reader(system_output("tasklist.exe", "/FO", "CSV", "/NH"))
    processes = {row[1]: row[0].lower() for row in rows if len(row) >= 2 and row[1].isdigit()}
    if not processes:
        raise OSError("无法读取进程列表")
    gui = GUI_EXE.lower() in processes.values()
    cores = {pid for pid, name in processes.items() if name == CORE_EXE.lower()}
    ports = configured_ports()
    listeners = {}
    for line in system_output("netstat.exe", "-ano", "-p", "TCP"):
        cols = line.split()
        if len(cols) == 5 and cols[0] == "TCP" and cols[2] == "0.0.0.0:0":
            listeners[cols[1]] = cols[-1]

    def owner(port):
        return listeners.get(f"{HOST}:{port}") or listeners.get(f"0.0.0.0:{port}")

    port = next((p for p in ports if owner(p) in cores), ports[-1])
    return {
        "gui_running": gui,
        "core_running": bool(cores),
        "proxy_http": f"http://{HOST}:{port}",
        "proxy_socks5": f"socks5://{HOST}:{port}",
        "port": port,
        "proxy_listening": owner(port) is not None,
        "proxy_owned_by_core": owner(port) in cores,
    }


def probe_exit(port=DEFAULT_PORT, timeout=9):
    # 显式 HTTPS CONNECT，避免 NO_PROXY 或 Windows 例外列表导致直连误报。
    deadline = time.monotonic() + timeout
    for host, path in (
        ("ipwho.is", "/?lang=zh-CN"),
        ("api.country.is", "/"),
        ("api.ipify.org", "/?format=json"),
    ):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            with closing(http.client.HTTPSConnection(HOST, port, timeout=min(3, remaining))) as conn:
                conn.set_tunnel(host, 443)
                conn.request("GET", path, headers={"Accept": "application/json"})
                with conn.getresponse() as response:
                    if response.status != 200:
                        continue
                    data = json.loads(response.read(16384))
            if not isinstance(data, dict) or data.get("success") is False:
                continue
            ip = ipaddress.ip_address(str(data.get("ip")))
            if not ip.is_global or ip.is_multicast:
                continue
            code = data.get("country" if host == "api.country.is" else "country_code")
            if host != "api.ipify.org" and not re.fullmatch("[A-Z]{2}", str(code)):
                continue
            return {
                "ip": str(ip),
                "country_code": code,
                "country": data.get("country") if host == "ipwho.is" else None,
                "region": data.get("region"),
                "city": data.get("city"),
                "source": host,
            }
        except (OSError, ValueError, http.client.HTTPException):
            continue
    return None


def inspect_status(local_only=False, timeout=9):
    start = time.monotonic()
    state = local_status()
    info = None
    if not state["core_running"]:
        reason = "core_not_running"
    elif not state["proxy_listening"]:
        reason = "port_not_listening"
    elif not state["proxy_owned_by_core"]:
        reason = "port_owner_mismatch"
    elif local_only:
        reason = "local_only"
    else:
        info = probe_exit(state["port"], timeout - (time.monotonic() - start))
        reason = "verified" if info else "exit_unverified"
    return dict(state, exit=info, connected=None if local_only else bool(info), reason=reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="只检查本机，不向外查询出口")
    args = parser.parse_args()
    try:
        state = inspect_status(args.local)
        ok = state["proxy_owned_by_core"] if args.local else state["connected"]
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        state, ok = (
            {"connected": False, "exit": None, "reason": "check_failed", "error": str(exc)},
            False,
        )
    print(json.dumps(state, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def entry():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())


if __name__ == "__main__":
    entry()
