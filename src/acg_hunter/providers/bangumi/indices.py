"""Bangumi /index/ directories. Public reads, author-only edits and own follows."""

import argparse
import json
import re
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from acg_hunter import USER_AGENT
from acg_hunter.providers.bangumi.bangumi import API, TYPES, NoRedirect, api, link, paged, pick
from acg_hunter.providers.bangumi.bangumi_auth import token
from acg_hunter.providers.bangumi.tracking import account, preview


def ident(value):
    match = re.fullmatch(
        r"(?:https://(?:bgm\.tv|bangumi\.tv|chii\.in)/index/)?([1-9][0-9]{0,9})/?", value
    )
    if not match or int(match[1]) > 2147483647:
        raise argparse.ArgumentTypeError("需要目录 ID 或 https://bangumi.tv/index/数字")
    return int(match[1])


def options(cmds):
    group = cmds.add_parser("index", help="读取和管理 Bangumi 主题目录")
    actions = group.add_subparsers(dest="action", required=True)
    for action, help_text in (
        ("show", "目录资料"),
        ("list", "分页查看目录条目"),
        ("create", "创建目录"),
        ("edit", "更改目录标题或简介"),
        ("delete", "预览或删除本人目录"),
        ("add", "加入目录条目"),
        ("update", "更新条目备注或排序"),
        ("remove", "移除目录内一个条目"),
        ("follow", "收藏目录"),
        ("unfollow", "取消收藏目录"),
    ):
        p = actions.add_parser(action, help=help_text)
        if action != "create":
            p.add_argument("index_id", type=ident)
        if action in ("show", "list"):
            p.add_argument("--mine", action="store_true", help="授权读取本人可见的目录")
        if action == "list":
            p.add_argument("--limit", type=int, default=20)
            p.add_argument("--offset", type=int, default=0)
            p.add_argument("--type", choices=TYPES)
        if action in ("create", "edit"):
            p.add_argument("--title", required=action == "create")
            p.add_argument("--description")
        if action in ("add", "update", "remove"):
            p.add_argument("id", type=int, help="作品 ID")
        if action in ("add", "update"):
            p.add_argument("--comment")
            p.add_argument("--sort", type=int, help="排序值，越小越靠前")
        if action not in ("show", "list"):
            p.add_argument("--apply", metavar="PREVIEW")
    return {"index": run}


def read(iid, key):
    info = api(f"/v0/indices/{iid}", token=key)
    if info["id"] != iid or not info["creator"]["username"]:
        raise ValueError("目录数据异常")
    return dict(
        pick(info, "id", "title", "creator", "total", "stat", "created_at", "updated_at", "nsfw"),
        desc=info["desc"],
        url=link("index", iid),
    )


def subjects(iid, key, limit, offset, kind=None):
    query = dict(limit=limit, offset=offset)
    if kind:
        query["type"] = TYPES[kind]
    data = api(f"/v0/indices/{iid}/subjects", query, token=key)
    if data["offset"] != offset:
        raise ValueError("目录分页偏移错误")

    def brief(row):
        return dict(
            pick(row, "id", "type", "name", "name_cn", "date", "added_at", "sort"),
            comment=row["comment"],
            url=link("subject", row["id"]),
        )

    return paged(data, brief)


def find(iid, sid, key):
    offset, total, seen = 0, None, set()
    while True:
        page = subjects(iid, key, 50, offset)
        if total is None:
            total = page["total"]
        if page["total"] != total or total < 0 or total > 10000:
            raise ValueError("目录过大或分页发生变化，无法确认收录情况")
        for row in page["items"]:
            if row["id"] in seen:
                raise ValueError("目录分页重复，请稍后重新核对")
            seen.add(row["id"])
            if row["id"] == sid:
                return row
        offset = page["next_offset"]
        if offset is None:
            if len(seen) != total:
                raise ValueError("未取得完整目录")
            return None


def send(key, method, path, payload):
    headers = {
        "Authorization": "Bearer " + key,
        "User-Agent": USER_AGENT,
    }
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()
    req = Request(API + path, method=method, data=body, headers=headers)
    with build_opener(NoRedirect).open(req, timeout=18) as response:
        if response.status not in (200, 204):
            raise ValueError("目录响应异常")
        raw = response.read()
        if raw.strip():
            data = json.loads(raw)
            if not isinstance(data, dict) or "error" in data:
                raise ValueError("目录响应异常")
            return data
        return {}


def run(args):
    action = args.action
    iid = getattr(args, "index_id", None)
    if action in ("show", "list"):
        key = token() if args.mine else None
        if action == "show":
            return read(iid, key)
        return dict(subjects(iid, key, args.limit, args.offset, args.type), url=link("index", iid))
    if action == "delete":
        from acg_hunter.providers.bangumi.p1 import delete_index

        return delete_index(args)
    key = token()
    me = account(key)
    result = dict(action=action, account=me["id"])
    follow = action in ("follow", "unfollow")
    path = "/v0/indices"
    info = {}
    payload = None
    if iid:
        info = read(iid, key)
        path += f"/{iid}"
        result.update(index=pick(info, "id", "title", "creator", "url", "updated_at"))
        if not follow and info["creator"]["username"] != me["username"]:
            raise ValueError("此账号不是目录创建者，仅允许查阅或管理本人的收藏关系")
    if follow:
        method = "POST" if action == "follow" else "DELETE"
        path += "/collect"
    elif action in ("create", "edit"):
        method = "POST" if action == "create" else "PUT"
        title = args.title if args.title is not None else info["title"]
        desc = args.description if args.description is not None else info.get("desc", "")
        if not title.strip() or len(title) > 80:
            raise ValueError("标题不能为空，转义后最多 80 字符")
        if info and title == info["title"] and desc == info["desc"]:
            return dict(result, status="unchanged")
        if info:
            result["previous_description"] = info["desc"]
        payload = dict(title=title, description=desc)
        result["visibility"] = "内容可能公开，请核对后发布"
    else:
        sid = args.id
        old = find(iid, sid, key)
        result.update(previous=old, subject_id=sid)
        path += "/subjects"
        if action == "add":
            if old:
                return dict(result, status="already_in_index")
            subject = api(f"/v0/subjects/{sid}", token=key)
            if subject["id"] != sid:
                raise ValueError("条目 ID 不一致")
            result["subject"] = pick(subject, "id", "name", "name_cn", "date", "type")
            method = "POST"
            payload = dict(subject_id=sid, comment=args.comment or "", sort=args.sort or 0)
        else:
            if not old:
                return dict(result, status="not_found", note="未找到目录内该条目，不执行修改或删除")
            path += f"/{sid}"
            if action == "remove":
                method = "DELETE"
            else:
                method = "PUT"
                order = args.sort if args.sort is not None else old.get("sort")
                if order is None:
                    raise ValueError("接口未返回旧排序值。请明确 --sort 后再修改备注，避免重置顺序")
                payload = dict(
                    sort=order, comment=args.comment if args.comment is not None else old["comment"]
                )
        if payload and not 0 <= payload["sort"] <= 4294967295:
            raise ValueError("无效排序值")
    result["payload"] = payload
    plan = preview(result, args.apply)
    if plan:
        return plan
    try:
        reply = send(key, method, path, payload)
        if follow:
            return dict(
                result,
                status="accepted",
                note="接口已接受请求，公开目录详情不提供本人收藏状态，无法独立复核。",
            )
        if action in ("create", "edit"):
            if action == "create":
                iid = reply["id"]
                if type(iid) is not int or iid <= 0:
                    raise ValueError("未取得有效目录 ID")
                result["created_url"] = link("index", iid)
            after = read(iid, key)
            result["after"] = after
            if (
                after["creator"]["username"] == me["username"]
                and after["title"] == payload["title"]
                and after["desc"] == payload["description"]
            ):
                return dict(result, status="verified")
        else:
            after = find(iid, sid, key)
            result["after"] = after
            if action == "remove" and after is None:
                return dict(result, status="verified")
            if payload and after and after["comment"] == payload["comment"]:
                if "sort" not in after:
                    return dict(
                        result, status="partially_verified", note="已复核收录及备注，接口未返回排序值。"
                    )
                if after["sort"] == payload["sort"]:
                    return dict(result, status="verified")
    except (HTTPException, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        if isinstance(exc, HTTPError):
            result.update(http=exc.code, retry_after=exc.headers.get("Retry-After"))
    return dict(
        result, status="unverified", note="未核实写入结果，请重新读取。不得自动重发或重复创建。"
    )
