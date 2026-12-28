"""Personal features of Bangumi Next. Topic publishing needs on-site verification."""

import re

from acg_hunter.providers.bangumi.bangumi import pick
from acg_hunter.providers.bangumi.bangumi_auth import token
from acg_hunter.providers.bangumi.p1 import call, change, me, status

PREFS = {
    "privateMessage",
    "timelineReply",
    "timelineCollectReply",
    "follow",
    "mentionNotification",
    "commentNotification",
    "friendNotification",
    "showNsfwSubject",
}
KINDS = {"subject": "subjects", "person": "persons", "character": "characters", "episode": "ep"}
BOARDS = ("group", "subject")


def options(cmds):
    actions = {}

    def add(name, help_text, handler, write=False, page=False):
        parser = cmds.add_parser(name, help=help_text)
        actions[name] = handler
        if write:
            parser.add_argument("--apply", metavar="PREVIEW")
        if page:
            parser.add_argument("--limit", type=int, default=15)
            parser.add_argument("--offset", type=int, default=0)
        return parser

    p = add("status", "核实登录及接口可用性", status)
    p.add_argument("--check", action="store_true", help="只读检查七类功能")
    p.add_argument("--details", action="store_true", help="额外请求官方令牌信息，可能不可用")
    p = add("notify", "读取通知", notice)
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--unread", action="store_true")
    p = add("mark-read", "标记指定通知已读", notice, True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--ids", help="通知 ID，逗号分隔")
    g.add_argument("--all", action="store_true", help="全部当前未读")
    p = add("privacy", "查询或调整账号隐私与通知偏好", privacy, True)
    p.add_argument("--set", choices=sorted(PREFS), dest="field")
    p.add_argument("--value", choices=("all", "friends", "none", "true", "false"))
    add("friends", "查询关注列表", relations, page=True)
    add("blocklist", "读取黑名单", relations)
    p = add("relationship", "关注、取关、拉黑或解除", relations, True)
    p.add_argument("action", choices=("follow", "unfollow", "block", "unblock"))
    p.add_argument("username", help="主页的用户名，不要填昵称")
    add("my-indexes", "我创建的目录", my_indexes, page=True)
    add("saved-indexes", "我收藏的目录", my_indexes, page=True)
    p = add("wiki", "读取或编辑维基条目", wiki, True)
    p.add_argument("kind", choices=KINDS)
    p.add_argument("id", type=int)
    p.add_argument("--field", choices=("name", "infobox", "summary", "nameCN", "duration", "date"))
    p.add_argument("--value")
    p.add_argument("--message")
    for name, desc in [
        ("topics", "小组或作品的讨论"),
        ("thread", "主题和回复"),
        ("post", "准备新主题"),
        ("reply", "准备回复"),
        ("edit-post", "编辑本人的帖子内容"),
    ]:
        p = add(name, desc, discussion, write=name == "edit-post", page=name in ("topics", "thread"))
        p.add_argument("board", choices=BOARDS)
        if name in ("topics", "post"):
            p.add_argument("parent", help="小组短名或作品 ID")
        else:
            p.add_argument("id", type=int, help="主题 ID，edit-post 需要楼层的 post ID")
        if name == "post":
            p.add_argument("--title", required=True)
        if name in ("post", "reply", "edit-post"):
            p.add_argument("--content", required=True)
        if name == "reply":
            p.add_argument("--reply-to", type=int, default=0)
    return actions


def page(data, args, render):
    rows = data["data"]
    total = data["total"]
    end = args.offset + len(rows)
    return dict(
        total=total,
        items=[render(row) for row in rows],
        next_offset=end if rows and end < total else None,
    )


def my_indexes(args):
    key = token()
    user = me(key)
    path = (
        "/collections/indexes" if args.cmd == "saved-indexes" else f"/users/{user['username']}/indexes"
    )
    data = call(key, path, limit=args.limit, offset=args.offset)

    def brief(row):
        row = row.get("index") or row
        return dict(
            pick(row, "id", "title", "uid", "private", "total", "updatedAt"),
            url=f"https://bgm.tv/index/{row['id']}",
        )

    return page(data, args, brief)


def notice(args):
    key = token()
    if args.cmd == "notify":
        if args.limit > 40:
            raise ValueError("通知每次最多 40 条")
        data = call(key, "/notify", limit=args.limit, **({"unread": "true"} if args.unread else {}))

        def brief(row):
            return dict(
                pick(row, "id", "title", "type", "mainID", "relatedID", "createdAt", "unread"),
                sender=pick(row.get("sender") or {}, "username", "nickname"),
            )

        return dict(items=[brief(row) for row in data["data"]], api_total=data["total"])
    user = me(key)

    def unread():
        return call(key, "/notify", limit=40, unread="true")

    now = unread()
    visible = [r["id"] for r in now["data"] if r.get("unread")]
    if args.all:
        if not visible:
            return dict(status="unchanged")
        payload = {}
        before = dict(visible_ids=visible, api_total=now["total"])
    else:
        if not re.fullmatch(r"[1-9][0-9]{0,15}(,[1-9][0-9]{0,15}){0,39}", args.ids):
            raise ValueError("需要 1 到 40 个正确的通知 ID")
        ids = sorted(set(map(int, args.ids.split(","))))
        if not set(ids) <= set(visible):
            raise ValueError("请核对最近 40 条未读通知的 ID，未读列表外不提交")
        payload = {"id": ids}
        before = dict(unread=ids)

    def check(_):
        data = unread()
        if args.all:
            return not data["data"]
        if any(r["id"] in ids for r in data["data"]):
            return False
        recent = call(key, "/notify", limit=40)["data"]
        return set(ids) <= {r["id"] for r in recent if r.get("unread") is False}

    return change(
        args,
        key,
        user,
        "mark_all_read" if args.all else "mark_read",
        "/clear-notify",
        "POST",
        payload,
        before,
        check,
    )


def privacy(args):
    key = token()
    if args.field is None and args.value is None and args.apply is None:
        data = call(key, "/privacy")
        return {
            k: {n: v for n, v in data[k].items() if n in PREFS} for k in ("settings", "preferences")
        }
    field = args.field
    value = args.value
    if not field or value is None:
        raise ValueError("需要同时提供 --set 和 --value")
    group = "settings"
    if field == "showNsfwSubject":
        if value not in ("true", "false"):
            raise ValueError("此偏好只接受 true/false")
        group = "preferences"
        value = value == "true"
    elif value not in ("all", "none") and not (
        value == "friends" and field not in ("follow", "friendNotification")
    ):
        raise ValueError("此设置不支持该值")
    user = me(key)

    def read():
        return call(key, "/privacy")[group][field]

    old = read()
    if old == value:
        return dict(status="unchanged")
    return change(
        args,
        key,
        user,
        "privacy",
        "/privacy",
        "PATCH",
        {group: {field: value}},
        {field: old},
        lambda _: read() == value,
    )


def relations(args):
    key = token()
    if args.cmd == "blocklist":
        return dict(ids=call(key, "/blocklist")["blocklist"])
    if args.cmd == "friends":
        return page(
            call(key, "/friends", limit=args.limit, offset=args.offset),
            args,
            lambda row: pick(row["user"], "id", "username", "nickname"),
        )
    if not re.fullmatch("[a-zA-Z0-9_]+", args.username):
        raise ValueError("请输入主页用户名")
    user = me(key)
    other = call(key, "/users/" + args.username)
    name = other["username"]
    if name != args.username or other["id"] == user["id"]:
        raise ValueError("请核对对方用户名，不能对本人操作")
    block = args.action in ("block", "unblock")
    field = "blocklist" if block else "friendlist"

    def exists():
        return other["id"] in call(key, "/" + field)[field]

    wanted = args.action in ("follow", "block")
    old = exists()
    if old == wanted:
        return dict(status="unchanged")
    path = ("/blocklist/" if block else "/friends/") + name
    return change(
        args,
        key,
        user,
        args.action,
        path,
        "PUT" if wanted else "DELETE",
        None,
        old,
        lambda _: exists() == wanted,
        target=pick(other, "id", "username", "nickname"),
    )


def wiki(args):
    key = token()
    path = f"/wiki/{KINDS[args.kind]}/{args.id}"

    def read():
        row = call(key, path)
        if row["id"] != args.id:
            raise ValueError("条目不匹配")
        return row

    row = read()
    if all(x is None for x in (args.field, args.value, args.message, args.apply)):
        return dict(entry=row)
    if not (args.field and args.value and args.value.strip() and args.message and args.message.strip()):
        raise ValueError("编辑需要字段、非空新值和修改理由")
    allowed = (
        ("name", "nameCN", "summary", "date", "duration")
        if args.kind == "episode"
        else ("name", "summary", "infobox")
    )
    if args.field not in allowed or row.get("locked") or row.get("redirect"):
        raise ValueError("字段不可编辑，或条目已锁定、已重定向")
    if args.field == "date" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.value):
        raise ValueError("日期应为 YYYY-MM-DD")
    old = row[args.field]
    if not isinstance(old, str):
        raise ValueError("未取得可比对的原字段")
    if old == args.value:
        return dict(status="unchanged")
    previous = {args.field: old if old or args.kind != "subject" else None}
    payload = {
        "commitMessage": args.message,
        "expectedRevision": previous,
        args.kind: {args.field: args.value},
    }
    return change(
        args,
        key,
        me(key),
        "wiki_edit",
        path,
        "PATCH",
        payload,
        previous,
        lambda _: read()[args.field] == args.value,
        title=row.get("name"),
        public=True,
    )


def discussion(args):
    key = token()
    board = args.board + "s"
    if args.cmd in ("topics", "post"):
        pattern = r"[1-9][0-9]{0,9}" if args.board == "subject" else r"[A-Za-z0-9_-]+"
        if not re.fullmatch(pattern, args.parent) or args.parent == "-":
            raise ValueError("需提供小组短名或有效的作品 ID")
        path = f"/{board}/{args.parent}"
        if args.cmd == "topics":
            data = call(key, path + "/topics", limit=args.limit, offset=args.offset)
            return page(
                data,
                args,
                lambda r: dict(
                    pick(r, "id", "title", "creatorID", "replyCount", "updatedAt"),
                    url=f"https://bgm.tv/{args.board}/topic/{r['id']}",
                ),
            )
        parent = call(key, path)
        if not args.title.strip() or not args.content.strip():
            raise ValueError("标题或正文为空")
        return draft(
            args,
            dict(
                parent=pick(parent, "id", "name", "nameCN", "title"),
                title=args.title,
                url=f"https://bgm.tv/{args.board}/{args.parent}",
                content=args.content,
            ),
        )
    if args.cmd == "edit-post":
        path = f"/{board}/-/posts/{args.id}"
        user = me(key)
        post = call(key, path)
        if post["id"] != args.id or post["creatorID"] != user["id"] or not args.content.strip():
            raise ValueError("只能修改本人发布的内容，新内容不能为空")
        if post["content"] == args.content:
            return dict(status="unchanged")

        def verify(_):
            current = call(key, path)
            return current["id"] == args.id and current["content"] == args.content

        return change(
            args,
            key,
            user,
            "edit_post",
            path,
            "PUT",
            {"content": args.content},
            post["content"],
            verify,
            topic=pick(post["topic"], "id", "title"),
            public=True,
        )
    data = call(key, f"/{board}/-/topics/{args.id}")
    if data["id"] != args.id:
        raise ValueError("主题不匹配")
    info = dict(id=args.id, title=data["title"], url=f"https://bgm.tv/{args.board}/topic/{args.id}")
    rows = data["replies"]
    if args.cmd == "reply":
        if not args.content.strip() or (args.reply_to and args.reply_to not in {r["id"] for r in rows}):
            raise ValueError("请核对回复内容和目标楼层 ID")
        return draft(args, dict(info, content=args.content, replyTo=args.reply_to))

    def brief(row):
        return dict(
            pick(row, "id", "creatorID", "createdAt", "content", "state"),
            replies=[
                pick(x, "id", "creatorID", "createdAt", "content") for x in row.get("replies", [])
            ],
        )

    return dict(
        info,
        **page(dict(data=rows[args.offset : args.offset + args.limit], total=len(rows)), args, brief),
    )


def draft(args, info):
    return dict(
        info,
        action=args.cmd,
        status="manual_required",
        note="草稿未发送。新帖和回复需在 Bangumi 页面由本人完成人机验证并发布。",
    )
