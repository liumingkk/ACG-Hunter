"""Local Bangumi credential, independent of browser sessions and search services."""

import getpass
import os
import re
import sys

from acg_hunter.core import credentials

TOKEN_PAGE = "https://next.bgm.tv/demo/access-token"


def validate(value):
    if not value or not re.fullmatch(r"[a-zA-Z0-9._~+/=-]{1,1024}", value):
        raise ValueError(
            "未配置有效的 Bangumi 令牌。请在本机运行 bangumi_auth.py，不要在聊天中发送令牌。"
        )
    return value


def saved():
    return credentials.saved("Bangumi")


def token():
    return validate(os.getenv("BANGUMI_ACCESS_TOKEN") or saved())


def store(value, uid):
    credentials.store("Bangumi", validate(value), uid)


def setup():
    if os.name != "nt" or not sys.stdin.isatty():
        raise ValueError("请在 Windows 本地交互终端运行。")
    from acg_hunter.providers.bangumi.bangumi import api

    print(
        "用自己的 Bangumi 账号登录并创建访问令牌，请按需勾选收藏、目录、讨论、维基、关系、通知、设置的相应权限。"
    )
    print(TOKEN_PAGE)
    value = validate(getpass.getpass("粘贴令牌后按 Enter（输入隐藏） ").strip())
    me = api("/v0/me", token=value)
    if not isinstance(me.get("id"), int) or me["id"] <= 0:
        raise ValueError("未核实账号")
    print("已核实 Bangumi UID", me["id"])
    if input("保存到本机 Windows 凭据管理器并替换原 Bangumi 凭据？[y/N] ").strip().lower() == "y":
        store(value, me["id"])
        if saved() != value:
            raise ValueError("保存失败")
        print("已保存。现在可向次元猎手说“检查我的 Bangumi 授权状态”。")
    else:
        print("未保存。")


def entry():
    try:
        setup()
    except (Exception, KeyboardInterrupt):
        print("配置未完成。请检查令牌、网络和 Windows 凭据权限。", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    entry()
