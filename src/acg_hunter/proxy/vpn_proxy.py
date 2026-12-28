#!/usr/bin/env python3
"""用法：python vpn_proxy.py -- curl.exe -fsS https://example.com"""

import os
import subprocess
import sys

from acg_hunter.proxy.vpn_status import local_status


def main():
    args = sys.argv[1:]
    if args and args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if args and args[0] == "--":
        args = args[1:]
    try:
        state = local_status()
        proxy = state["proxy_http"]
        settings = {k: proxy for k in ("http_proxy", "https_proxy", "all_proxy")}
        if not args:
            for k, value in settings.items():
                print(f"{k}={value}")
            return 0
        if not state["proxy_owned_by_core"]:
            print(
                "未确认 iKuuu 内核监听此端口，未运行子命令。请先检查 vpn_status.py。", file=sys.stderr
            )
            return 1
        env = os.environ.copy()
        env.update(settings)
        env.update({k.upper(): value for k, value in settings.items()})
        # 只保留回环例外，防止继承的 NO_PROXY=* 将外部请求改成直连。
        env["NO_PROXY"] = env["no_proxy"] = "localhost,127.0.0.1,::1"
        return subprocess.call(args, env=env)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"代理检查或命令执行失败：{exc}", file=sys.stderr)
        return 1


def entry():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())


if __name__ == "__main__":
    entry()
