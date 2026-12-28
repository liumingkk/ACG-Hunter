#!/usr/bin/env python3
"""在需要时启动一次 iKuuu 客户端，等待本地代理及 HTTPS 出口就绪。"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from acg_hunter.proxy.vpn_status import inspect_status

APP_EXE = ""


def ensure(timeout):
    start = time.monotonic()
    deadline = start + timeout
    started = False
    state = None
    while time.monotonic() < deadline:
        state = inspect_status(timeout=max(0, deadline - time.monotonic()))
        if state["connected"]:
            code = state["exit"]["country_code"] or "地区未核实"
            print(f"iKuuu 代理出口已验证（{code}），耗时 {time.monotonic() - start:.1f} 秒。")
            return 0
        if state["proxy_listening"] and not state["proxy_owned_by_core"]:
            print("代理端口由其他进程占用，请核对 iKuuu 端口。", file=sys.stderr)
            return 1
        if not (started or state["gui_running"] or state["proxy_owned_by_core"]):
            app = Path(os.environ.get("IKUUU_EXE", APP_EXE))
            if not app.is_absolute() or app.name.lower() != "ikuuuvpn.exe" or not app.is_file():
                raise FileNotFoundError("请将 IKUUU_EXE 指向本机 iKuuuVPN.exe 的完整路径")
            print("正在启动 iKuuuVPN 客户端…", flush=True)
            subprocess.Popen(
                [str(app)],
                cwd=str(app.parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
            started = True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(2, remaining / 2))
    if state and state["proxy_owned_by_core"]:
        print("本地代理正在监听，但出口尚未验证。请检查网络或稍后再查。", file=sys.stderr)
    else:
        print("等待超时。请检查客户端登录、连接状态和本地代理端口。", file=sys.stderr)
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=90, help="最长等待秒数，默认 90")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout 必须是正整数")
    try:
        return ensure(args.timeout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"iKuuu 启动或检查失败：{exc}", file=sys.stderr)
        return 1


def entry():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())


if __name__ == "__main__":
    entry()
