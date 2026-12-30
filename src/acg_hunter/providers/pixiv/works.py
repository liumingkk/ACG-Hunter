"""Public Pixiv catalogue. No login, novel body text, signed links or images are returned."""

import re
from urllib.parse import parse_qs, quote, urlsplit

from acg_hunter.providers.pixiv.pixiv_client import BASE, need, number

TYPES = {"illust": "illustrations", "manga": "manga", "novel": "novels"}


def link(kind, key):
    return BASE + ("/novel/show.php?id=" if kind == "novel" else "/artworks/") + key


def resolve(value):
    m = re.fullmatch(r"(illust|manga|art|novel):(\d+)", value)
    if m:
        return m[1], number(m[2])
    p = urlsplit(value)
    need(
        p.netloc in ("pixiv.net", "www.pixiv.net") and p.scheme == "https",
        "请使用 Pixiv 原链接或 illust:编号、manga:编号、novel:编号",
    )
    path = re.sub("^/[a-z]{2}/", "/", p.path).rstrip("/")
    if path == "/novel/show.php":
        ids = parse_qs(p.query).get("id", [])
        need(len(ids) == 1, "小说 ID 不明确")
        return "novel", number(ids[0])
    m = re.fullmatch("/artworks/([0-9]+)", path)
    need(m, "只接受单件插画、漫画或小说")
    return "art", number(m[1])


def family(kind):
    return "novel" if kind == "novel" else "illust"


def names(tags):
    if isinstance(tags, dict):
        tags = tags.get("tags", [])
    return [
        s
        for t in tags or []
        if (s := t.get("tag") if isinstance(t, dict) else t) and isinstance(s, str)
    ]


def summary(data, novel):
    key = number(data["id"])
    kind = "novel" if novel else {0: "illust", 1: "manga", 2: "ugoira"}.get(int(data["illustType"]))
    need(kind, "未知作品类型")
    return dict(
        id=key,
        kind=kind,
        title=data["title"],
        url=link(kind, key),
        author=data.get("userName"),
        author_id=str(data.get("userId") or ""),
        tags=names(data.get("tags"))[:25],
        created=data.get("createDate"),
        pages=data.get("pageCount"),
        characters=data.get("textCount", data.get("characterCount")),
        language=data.get("language"),
        ai_generated=data.get("aiType") in (2, "2"),
        bookmark_count=data.get("bookmarkCount"),
        like_count=data.get("likeCount"),
    )


def work(client, value):
    kind, key = resolve(value)
    data = client.request("/ajax/" + family(kind) + "/" + key)
    need(not data.get("isMasked") and data.get("xRestrict") == 0, "作品不可见或超出全年龄范围")
    item = summary(data, kind == "novel")
    need(
        item["id"] == key and (kind == "art" or item["kind"] == kind), "作品类型或标识不符，请核实链接"
    )
    return item, data


def search(client, a):
    word = a.query.strip()
    need(
        1 <= len(word) <= 100 and word not in (".", "..") and not re.search(r"[/\\\x00-\x1f]", word),
        "请提供 1–100 字的作品名、角色名或标签",
    )
    need(1 <= a.page <= 1000, "页码范围 1–1000")
    params = dict(
        word=word,
        order="date_d",
        mode="safe",
        p=a.page,
        s_mode={"tag": "s_tag", "exact": "s_tag_full", "title": "s_tc"}[a.match],
        type=a.kind,
    )
    if a.no_ai:
        params["ai_type"] = 1
    body = client.request("/ajax/search/" + TYPES[a.kind] + "/" + quote(word, safe=""), params)
    section = body[a.kind]
    rows = section["data"]
    need(isinstance(rows, list), "未识别作品列表")
    results = []
    for row in rows:
        if not row.get("id") or row.get("isMasked") or row.get("xRestrict") != 0:
            continue
        item = summary(row, a.kind == "novel")
        if item["kind"] != a.kind or (a.no_ai and item["ai_generated"]):
            continue
        if a.author and a.author.casefold() not in (
            item["author_id"],
            (item["author"] or "").casefold(),
        ):
            continue
        if a.language and a.language != item["language"]:
            continue
        if any(t.casefold() not in {n.casefold() for n in item["tags"]} for t in a.tag):
            continue
        results.append(item)
    last = section.get("lastPage")
    return dict(
        status="results" if results else "empty_page",
        query=word,
        kind=a.kind,
        ai_filter="exclude" if a.no_ai else "include",
        page=a.page,
        reported_total=section.get("total"),
        matched_on_page=len(results),
        next_page=a.page + 1 if rows and (last is None or a.page < int(last)) else None,
        items=results[: a.limit],
    )


def profile(client, uid):
    uid = number(uid)
    data = client.request("/ajax/user/" + uid, dict(full=1))
    need(str(data["userId"]) == uid, "账户标识不符")
    return dict(
        status="profile",
        uid=uid,
        name=data["name"],
        handle=data.get("pixivId"),
        following=data.get("following"),
        url=BASE + "/users/" + uid,
    )


def bookmarks(client, a):
    need(0 <= a.offset <= 1000000, "offset 超出范围")
    branch = "novels" if a.kind == "novel" else "illusts"
    path = f"/ajax/user/{client.uid}/{branch}/bookmarks"
    data = client.request(
        path,
        dict(
            rest="hide" if a.visibility == "private" else "show",
            tag=a.tag,
            limit=a.limit,
            offset=a.offset,
        ),
    )
    rows = data["works"]
    tags = data.get("bookmarkTags") or {}
    items = []
    for row in rows:
        if not row.get("id") or row.get("isMasked") or row.get("xRestrict") != 0:
            continue
        item = summary(row, branch == "novels")
        if a.kind != "art" and a.kind != item["kind"]:
            continue
        key = (row.get("bookmarkData") or {}).get("id")
        item.update(
            bookmark_id=key, bookmark_tags=tags.get(str(key)) if isinstance(tags, dict) else None
        )
        items.append(item)
    end = a.offset + len(rows)
    return dict(
        status="bookmarks",
        uid=client.uid,
        visibility=a.visibility,
        kind=a.kind,
        section_total=data["total"],
        next_offset=end if rows and end < int(data["total"]) else None,
        items=items,
    )
