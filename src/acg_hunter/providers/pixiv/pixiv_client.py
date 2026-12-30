"""Single-origin Pixiv client. Login data is local and never travels on search requests."""

import getpass
import json
import os
import re
import sys
from contextlib import nullcontext
from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from acg_hunter import USER_AGENT
from acg_hunter.core import credentials
from acg_hunter.core.rate_limit import guard

BASE = "https://www.pixiv.net"


class Problem(ValueError):
    pass


def need(ok, why):
    if not ok:
        raise Problem(why)
    return ok


def number(value):
    s = str(value)
    need(re.fullmatch("[1-9][0-9]{0,17}", s), "无效的 Pixiv 编号")
    return s


def valid(value):
    need(
        value and re.fullmatch(r"[1-9][0-9]{0,17}_[a-zA-Z0-9._%-]{8,500}", value),
        "请在本机运行 setup-pixiv.cmd，只输入本人 PHPSESSID 的值",
    )
    return value


def saved():
    return credentials.saved("Pixiv")


def store(value):
    credentials.store("Pixiv", valid(value), value.split("_")[0])


def credential():
    return os.environ.get("PIXIV_PHPSESSID") or saved()


class NoJump(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Identity(HTMLParser):
    def __init__(self):
        super().__init__()
        self.legacy = {}
        self.chunks = []
        self.active = False

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "meta" and (d.get("name") == "global-data" or d.get("id") == "meta-global-data"):
            self.legacy = json.loads(d["content"])
        if tag == "script":
            self.active = d.get("id") == "__NEXT_DATA__"

    def handle_data(self, text):
        if self.active:
            self.chunks.append(text)

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False

    def verify(self, expected):
        if self.chunks:
            props = json.loads("".join(self.chunks))["props"]["pageProps"]
            need(props.get("isLoggedIn") is not False, "会话已过期，请在本机重新配置")
            state = props["serverSerializedPreloadedState"]
            if isinstance(state, str):
                state = json.loads(state)
            user = state.get("userData", {}).get("self") or {}
            token = state.get("api", {}).get("token")
        else:
            user = self.legacy.get("userData") or {}
            token = self.legacy.get("token")
        if isinstance(user, (str, int)):
            user = {"id": user}
        need(
            str(user.get("id") or user.get("userId")) == expected,
            "未能核实 Pixiv 账户，会话可能过期或页面已更改",
        )
        return token


class Client:
    def __init__(self, secret=None):
        self.session = valid(secret) if secret else None
        self.uid = None
        self.token = None
        self.posted = False
        self.opener = build_opener(NoJump)

    def login(self):
        need(self.session, "未连接 Pixiv。请在本机运行 setup-pixiv.cmd")
        uid = self.session.split("_")[0]
        parser = Identity()
        parser.feed(self.request("/"))
        parser.close()
        self.token = parser.verify(uid)
        self.uid = uid
        return self

    def request(self, path, params=None, payload=None):
        need(path == "/" or path.startswith("/ajax/"), "仅限 Pixiv 站内接口")
        url = BASE + path + ("?" + urlencode(params) if params else "")
        headers = {
            "User-Agent": USER_AGENT,
            "Referer": BASE + "/",
            "Accept-Encoding": "identity",
            "Accept-Language": "zh-CN,ja;q=0.8",
            "Cache-Control": "no-cache",
        }
        if self.session:
            headers["Cookie"] = "PHPSESSID=" + self.session
        data = None
        if payload is not None:
            need(
                self.uid and self.token and not self.posted,
                "写操作需要有效会话和站内校验令牌，每次只提交一次",
            )
            headers.update(
                {
                    "X-CSRF-TOKEN": self.token,
                    "Origin": BASE,
                    "Content-Type": "application/json; charset=utf-8",
                }
            )
            data = json.dumps(payload, ensure_ascii=False).encode("utf8")
            self.posted = True
        with (
            nullcontext() if self.session else guard(BASE),
            self.opener.open(Request(url, headers=headers, data=data), timeout=18) as r,
        ):
            raw = r.read(12000001)
            need(r.status == 200 and 0 < len(raw) <= 12000000, "响应异常或超过大小限制")
        if path == "/":
            return raw.decode("utf8")
        doc = json.loads(raw)
        need(
            doc.get("error") is False and "body" in doc,
            "Pixiv 未接受请求或作品不可见，请检查会话及权限",
        )
        return doc["body"]


def setup():
    need(os.name == "nt" and sys.stdin.isatty(), "请在 Windows 本机终端运行")
    print("仅限本人 Pixiv 会话。选择 1 连接或更换账户，2 删除本机凭据，其他退出。")
    choice = input("> ").strip()
    if choice == "2":
        if saved() and input("仅移除本机 Pixiv 凭据？[y/N] ").lower() == "y":
            credentials.forget("Pixiv")
            print("已移除，不影响网站登录、环境变量或本地清单。")
        return
    if choice != "1":
        return
    print("在自己已登录的 www.pixiv.net 站点，从开发者工具 → 应用 → Cookie 找到 PHPSESSID。")
    print("该值具有登录权限，只在此窗口输入值，不要粘贴整串 Cookie 或发送给任何人。")
    value = valid(getpass.getpass("PHPSESSID（隐藏输入） ").strip())
    client = Client(value).login()
    print("已核实 Pixiv UID", client.uid, "写入校验令牌可用" if client.token else "只读")
    if input("保存到当前 Windows 用户凭据管理器并替换旧 Pixiv 会话？[y/N] ").lower() == "y":
        store(value)
        need(saved() == value, "保存失败")
        print("保存成功，请向次元猎手说“检查我的 Pixiv 账户”。")


def entry():
    try:
        setup()
    except (Exception, KeyboardInterrupt) as e:
        print(str(e) if isinstance(e, Problem) else "配置未完成，请检查网络、会话和凭据权限。")
        sys.exit(1)


if __name__ == "__main__":
    entry()
