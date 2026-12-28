"""Single-work, read-before-write Pixiv actions and a separate offline favorites list."""

import sqlite3

from acg_hunter.core.config import data_dir
from acg_hunter.providers.pixiv.pixiv_client import need, number
from acg_hunter.providers.pixiv.works import family, link, names, resolve, work


def privacy(b):
    need(b.get("private") in (False, True, 0, 1), "无法确认原收藏可见范围")
    return "private" if b["private"] else "public"


def clean_tags(tags):
    tags = list(dict.fromkeys(x.strip() for x in tags))
    need(
        len(tags) <= 10 and all(0 < len(x) <= 30 and not any(c.isspace() for c in x) for x in tags),
        "收藏标签最多 10 个，每个 1–30 字且不含空白",
    )
    return tags


def details(client, kind, key):
    d = client.request(f"/ajax/{kind}/{key}/bookmarkData")
    need(isinstance(d, dict), "无法读取收藏详情")
    if isinstance(d.get("bookmarkData"), dict):
        d = {**d, **d["bookmarkData"]}
    result = {}
    if "tags" not in d and "bookmarkTags" in d:
        d["tags"] = d["bookmarkTags"]
    if isinstance(d.get("tags"), list):
        tags = names(d["tags"])
        if len(tags) == len(d["tags"]):
            result["tags"] = tags
    if "comment" in d and isinstance(d["comment"], (str, type(None))):
        result["comment"] = d["comment"] or ""
    return result


def bookmark(client, a, item, data):
    kind = family(item["kind"])
    key = item["id"]
    b = data["bookmarkData"]
    current = None if b is None else dict(bookmark_id=number(b["id"]), visibility=privacy(b))
    if current and (
        a.op == "get"
        or (a.op == "update" and (a.tag is not None or a.clear_tags or a.comment is not None))
    ):
        current.update(details(client, kind, key))
    if a.op == "get":
        return dict(status="bookmark", current=current)
    need(a.op in ("add", "update", "remove"), "未知收藏操作")
    if a.op in ("remove", "add") and bool(b) == (a.op == "add"):
        return dict(status="unchanged", current=current)
    if a.op == "update":
        need(current, "尚未收藏，请使用 add")
    if a.op == "remove":
        return dict(
            endpoint="remove",
            payload={"bookmarkIds": [current["bookmark_id"]]},
            before=current,
            after=None,
        )
    need(data.get("isBookmarkable") is not False, "该作品不可收藏")
    old = current or {}
    visibility = a.visibility or old.get("visibility", "private")
    if current and a.tag is None and not a.clear_tags and a.comment is None:
        if visibility == current["visibility"]:
            return dict(status="unchanged", current=current)
        return dict(
            endpoint="edit_restrict",
            payload={"bookmarkIds": [current["bookmark_id"]], "bookmarkRestrict": visibility},
            before=current,
            after={"visibility": visibility},
        )
    tags = (
        clean_tags(a.tag)
        if a.tag is not None
        else []
        if a.clear_tags or not current
        else old.get("tags")
    )
    comment = a.comment if a.comment is not None else old.get("comment") if current else ""
    need(
        tags is not None and comment is not None,
        "无法读取原标签或备注，请明确给出完整标签和备注，防止覆盖",
    )
    need(len(comment) <= 140, "收藏备注最多 140 字")
    after = dict(visibility=visibility, tags=tags, comment=comment)
    if all(old.get(k) == v for k, v in after.items()):
        return dict(status="unchanged", current=current)
    return dict(
        endpoint="add",
        payload={
            kind + "_id": int(key),
            "restrict": int(visibility == "private"),
            "tags": tags,
            "comment": comment,
        },
        before=current,
        after=after,
    )


def account_action(client, a):
    if a.apply:
        need(a.account == client.uid, "提交时请指定已核实的本人 UID --account")
    item, data = work(client, a.work)
    kind = family(item["kind"])
    context = dict(uid=client.uid, work=item, action=a.cmd + " " + a.op)
    if a.cmd == "like":
        need(data.get("likeData") in (True, False, 0, 1), "无法判断当前点赞状态")
        liked = bool(data["likeData"])
        if a.op == "get":
            return dict(context, status="like_status", liked=liked)
        if liked:
            return dict(context, status="unchanged", liked=True)
        if not a.apply:
            return dict(
                context, status="preview", irreversible=True, note="每天每件作品一次，提交后不能取消"
            )
        need(a.irreversible, "不可撤销，须明确授权后传 --irreversible")
        client.request(f"/ajax/{kind}s/like", payload={kind + "_id": item["id"]})
        _, after = work(client, a.work)
        need(after.get("likeData") is True, "暂未核实点赞结果")
        return dict(context, status="verified", liked=True)
    plan = bookmark(client, a, item, data)
    if "status" in plan:
        return dict(context, **plan)
    if not a.apply:
        return dict(context, status="preview", before=plan["before"], after=plan["after"])
    client.request(f"/ajax/{kind}s/bookmarks/" + plan["endpoint"], payload=plan["payload"])
    _, actual = work(client, a.work)
    b = actual["bookmarkData"]
    expected = plan["after"]
    if expected is None:
        need(b is None, "未核实移除结果")
    else:
        need(b and privacy(b) == expected["visibility"], "未核实收藏范围")
        if "tags" in expected:
            current = details(client, kind, item["id"])
            need(
                "tags" in current and sorted(current["tags"]) == sorted(expected["tags"]), "未核实标签"
            )
            if expected["comment"] or "comment" in current or (plan["before"] or {}).get("comment"):
                need(current.get("comment") == expected["comment"], "未核实备注")
    return dict(context, status="verified", current=expected)


def favorites(a):
    # Explicit, offline list. Never infer a complete Pixiv Like history from it.
    path = data_dir() / "pixiv/favorites.sqlite3"
    status = {"scope": "local_only", "note": "仅当前 Windows 用户的本地喜欢清单，不同步 Pixiv 点赞"}
    if not path.exists():
        if a.op == "list":
            return dict(status, status="local", items=[])
        kind, key = resolve(a.work)
        if a.op == "get":
            return dict(status, status="local", current=None)
        if a.op == "add" and not a.apply:
            need(len(a.note or "") <= 500, "本地备注最多 500 字")
            return dict(status, status="preview", action=a.op, url=link(kind, key), note_after=a.note)
        need(a.op == "add", "本地清单中没有该条目")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS favorites (
                family TEXT, work_id TEXT, url TEXT, note TEXT, updated TEXT, PRIMARY KEY(family,work_id))""")
            if a.op == "list":
                rows = db.execute(
                    "SELECT * FROM favorites ORDER BY updated DESC,rowid DESC LIMIT ? OFFSET ?",
                    (a.limit, a.offset),
                )
                return dict(status, status="local", items=[dict(x) for x in rows])
            kind, key = resolve(a.work)
            pair = (family(kind), key)
            row = db.execute("SELECT * FROM favorites WHERE family=? AND work_id=?", pair).fetchone()
            if a.op == "get":
                return dict(status, status="local", current=dict(row) if row else None)
            if a.op == "add":
                need(not row, "本地清单已有该条目")
            else:
                need(row, "本地清单中没有该条目")
            need(len(a.note or "") <= 500, "本地备注最多 500 字")
            if not a.apply:
                return dict(
                    status, status="preview", action=a.op, url=link(kind, key), note_after=a.note
                )
            if a.op == "remove":
                db.execute("DELETE FROM favorites WHERE family=? AND work_id=?", pair)
            elif a.op == "add":
                db.execute(
                    "INSERT INTO favorites VALUES (?,?,?,?,datetime('now'))",
                    (*pair, link(kind, key), a.note or ""),
                )
            elif a.op == "update":
                db.execute(
                    "UPDATE favorites SET note=?,updated=datetime('now') WHERE family=? AND work_id=?",
                    (a.note, *pair),
                )
            return dict(status, status="local_saved", action=a.op, url=link(kind, key))
    finally:
        db.close()
