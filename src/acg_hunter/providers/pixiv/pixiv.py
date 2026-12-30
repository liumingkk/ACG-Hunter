"""Pixiv public catalogue, personal bookmarks and Likes."""

import argparse
import json
import sqlite3
import sys
from http.client import HTTPException
from urllib.error import HTTPError

from acg_hunter.core.rate_limit import http_error
from acg_hunter.providers.pixiv.personal import account_action, favorites
from acg_hunter.providers.pixiv.pixiv_client import Client, Problem, credential, need
from acg_hunter.providers.pixiv.works import TYPES, bookmarks, profile, search, work


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("me")
    sub.add_parser("user").add_argument("uid")
    sub.add_parser("show").add_argument("work")
    s = sub.add_parser("search")
    s.add_argument("kind", choices=TYPES)
    s.add_argument("query")
    s.add_argument("--match", choices=["tag", "exact", "title"], default="tag")
    s.add_argument("--page", type=int, default=1)
    s.add_argument("--tag", action="append", default=[])
    s.add_argument("--author")
    s.add_argument("--language")
    ai = s.add_mutually_exclusive_group()
    ai.add_argument(
        "--include-ai", dest="no_ai", action="store_false", help="保留 AI 作品和其他作品（默认）"
    )
    ai.add_argument(
        "--exclude-ai",
        "--no-ai",
        dest="no_ai",
        action="store_true",
        help="排除 Pixiv 标记为 AI 生成的作品",
    )
    s.set_defaults(no_ai=False)
    s.add_argument("--limit", type=int, default=5)
    b = sub.add_parser("bookmarks")
    b.add_argument("kind", choices=["art", *TYPES])
    b.add_argument("--visibility", choices=["private", "public"], default="public")
    b.add_argument("--tag", default="")
    b.add_argument("--offset", type=int, default=0)
    b.add_argument("--limit", type=int, default=20)
    for cmd, ops in [
        ("like", "get add"),
        ("bookmark", "get add update remove"),
        ("favorites", "list get add update remove"),
    ]:
        actions = sub.add_parser(cmd).add_subparsers(dest="op", required=True)
        for op in ops.split():
            p = actions.add_parser(op)
            if op == "list":
                p.add_argument("--offset", type=int, default=0)
                p.add_argument("--limit", type=int, default=20)
                continue
            p.add_argument("work")
            if cmd != "favorites":
                p.add_argument("--account")
            p.set_defaults(apply=False)
            if op == "get":
                continue
            p.add_argument("--apply", action="store_true")
            if cmd == "like":
                p.add_argument("--irreversible", action="store_true")
            elif cmd == "favorites":
                if op == "remove":
                    p.set_defaults(note=None)
                else:
                    p.add_argument("--note", required=op == "update")
            elif op != "remove":
                p.add_argument("--visibility", choices=["public", "private"])
                t = p.add_mutually_exclusive_group()
                t.add_argument("--tag", action="append")
                t.add_argument("--clear-tags", action="store_true")
                p.add_argument("--comment")
    a = parser.parse_args(argv)
    if not 1 <= getattr(a, "limit", 1) <= 48 or not 0 <= getattr(a, "offset", 0) <= 1000000:
        parser.error("limit 1–48，offset 0–1000000")
    if getattr(a, "language", None) and a.kind != "novel":
        parser.error("--language 仅适用于小说")
    return a


def run(a):
    client = None
    try:
        if a.cmd == "favorites":
            return favorites(a)
        if a.cmd == "search":
            return search(Client(), a)
        if a.cmd == "show":
            return dict(status="work", item=work(Client(), a.work)[0])
        if a.cmd == "user":
            return profile(Client(), a.uid)
        secret = credential()
        if not secret:
            return dict(
                status="not_configured",
                note="公开检索可用。账户连接请在本机运行 setup-pixiv.cmd，不在聊天中提交会话。",
            )
        client = Client(secret).login()
        if getattr(a, "account", None):
            need(a.account == client.uid, "UID 不符，操作已停止")
        if a.cmd == "status":
            return dict(
                status="connected",
                uid=client.uid,
                csrf_available=bool(client.token),
                writes_tested=False,
            )
        if a.cmd == "me":
            return profile(client, client.uid)
        if a.cmd == "bookmarks":
            return bookmarks(client, a)
        return account_action(client, a)
    except (
        sqlite3.Error,
        ValueError,
        HTTPException,
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        OverflowError,
    ) as e:
        if client and client.posted:
            return dict(status="unverified", note="已尝试提交，结果未核实。只读回查，不自动重试。")
        if isinstance(e, HTTPError):
            return http_error(e)
        return dict(status="error", reason=str(e) if isinstance(e, Problem) else type(e).__name__)


def entry():
    sys.stdout.reconfigure(encoding="utf8")
    result = run(parse())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(
        int(
            result["status"]
            in ("error", "unverified", "not_configured", "rate_limited", "temporarily_unavailable")
        )
    )


if __name__ == "__main__":
    entry()
