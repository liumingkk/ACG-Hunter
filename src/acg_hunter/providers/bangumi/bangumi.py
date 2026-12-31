#!/usr/bin/env python3
"""Bangumi research, watch progress and themed directories via API. Python 3.11+."""

import argparse
import json
import re
import sys
from collections import Counter
from contextlib import nullcontext
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from acg_hunter import USER_AGENT
from acg_hunter.core.rate_limit import guard, http_error
from acg_hunter.normalization.characters import EXTRA, labels, norm

API = "https://api.bgm.tv"
TYPES = {"book": 1, "anime": 2, "music": 3, "game": 4, "real": 6}
ENTITIES = ("subject", "person", "character")
KINDS = ENTITIES + ("game-character", "studio", "publisher", "industry", "mangaka", "seiyu", "event")
EP_TYPES = ("本篇", "特别篇", "OP", "ED", "预告/宣传", "MAD", "其他")
STATES = {"wish": 1, "done": 2, "doing": 3, "hold": 4, "dropped": 5}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api(path, params=None, payload=None, token=None):
    url = API + path + ("?" + urlencode(params) if params else "")
    headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    body = None
    if payload is not None:
        if path not in ("/v0/search/persons", "/v0/search/characters", "/v0/search/subjects"):
            raise ValueError("只允许向搜索接口发送 POST")
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(url, data=body, headers=headers)
    with nullcontext() if token else guard(API), build_opener(NoRedirect).open(req, timeout=16) as r:
        if r.headers.get_content_type() != "application/json":
            raise ValueError("返回内容不是 Bangumi JSON，无法确认检索结果")
        raw = r.read()
        if not raw.strip():
            raise ValueError("接口返回空响应，无法确认检索结果")
        data = json.loads(raw)
    if not isinstance(data, (list, dict)) or isinstance(data, dict) and "error" in data:
        raise ValueError("接口未返回预期数据")
    return data


def link(kind, ident):
    return f"https://bgm.tv/{kind}/{int(ident)}"


def pick(row, *fields):
    return {k: row[k] for k in fields if row.get(k) is not None and row[k] != ""}


def card(kind, row, full=False):
    result = pick(
        row,
        "id",
        "type",
        "name",
        "name_cn",
        "career",
        "date",
        "platform",
        "eps",
        "total_episodes",
        "volumes",
        "staff",
        "relation",
        "subject_id",
        "subject_type",
        "subject_name",
        "subject_name_cn",
        "air_date",
    )
    result["url"] = link(kind, row["id"])
    if row.get("subject_id"):
        result["subject_url"] = link("subject", row["subject_id"])
    if kind == "person":
        result["entity_type"] = {1: "个人", 2: "机构", 3: "组合"}.get(row.get("type"))
    if row.get("rating"):
        result["rating"] = pick(row["rating"], "score", "rank", "total")
    if row.get("actors"):
        result["actors"] = [
            dict(id=a["id"], name=a["name"], url=link("person", a["id"])) for a in row["actors"]
        ]
    if row.get("summary"):
        length = 2400 if full else 130
        result["summary"] = row["summary"][:length]
        if len(row["summary"]) > length:
            result["summary"] += "…"
    info = []
    for item in row.get("infobox") or []:
        key, value = item.get("key"), item.get("value")
        if key in ("简体中文名", "中文名") and isinstance(value, str):
            result["name_cn"] = value
        if key == "别名" and isinstance(value, list):
            aliases = [
                v["v"]
                for v in value
                if isinstance(v, dict)
                and v.get("v")
                and v.get("k") not in ("本名", "原名", "真名", "昵称")
            ]
            if aliases:
                result["aliases"] = list(dict.fromkeys(aliases))[:12]
        elif full and key not in ("本名", "原名", "真名", "昵称"):
            info.append(item)
    if full:
        result["infobox"] = info
    return result


def paged(data, transform):
    rows = data["data"]
    if not isinstance(rows, list):
        raise ValueError("分页数据格式错误")
    end = data["offset"] + len(rows)
    total = data["total"]
    if not rows and total > data["offset"]:
        raise ValueError("接口分页为空但仍有未读记录")
    return {
        "total": total,
        "offset": data["offset"],
        "returned": len(rows),
        "next_offset": end if rows and end < total else None,
        "items": [transform(r) for r in rows],
    }


def page(args):
    return {"limit": args.limit, "offset": args.offset}


def identities(items, term, subject_id=None):
    matches = {}
    for row in items:
        names = labels(row)
        if any(norm(term) == norm(n) for n in names):
            matches[row["id"]] = dict(
                key="bgm:character:" + str(row["id"]),
                id=row["id"],
                display=names[0],
                names=names,
                original=row["name"],
            )
    if subject_id and matches:
        cast = api(f"/v0/subjects/{subject_id}/characters")
        ids = {r["id"] for r in cast}
        matches = {k: v for k, v in matches.items() if k in ids}
    return list(matches.values())


def search(args):
    rank = args.cmd == "rank"
    kind = "subject" if rank else args.kind
    entity = "character" if kind == "game-character" else kind if kind in ENTITIES else "person"
    term = "" if rank else args.keyword.strip()
    if not rank and not term:
        raise ValueError("关键词不能为空")
    payload = {"keyword": term}
    if entity == "subject":
        filters = {}
        if args.type:
            filters["type"] = [TYPES[args.type]]
        if rank:
            payload["sort"] = "rank"
            filters["rank"] = [">0"]
        if filters:
            payload["filter"] = filters
    elif args.type:
        raise ValueError("人物或角色的作品类型须通过 related 关系查询核对")
    elif kind in ("seiyu", "mangaka"):
        payload["filter"] = {"career": [kind]}
    path = f"/v0/search/{entity}s"
    data = api(path, page(args), payload)
    result = paged(data, lambda row: card(entity, row))
    result.update(kind=kind, keyword=term, source=API + path, entity=entity)
    if not rank:
        for row in result["items"]:
            names = [row.get("name"), row.get("name_cn")] + row.get("aliases", [])
            row["exact_name"] = any(norm(n) == norm(term) for n in names if isinstance(n, str))
        result["items"].sort(
            key=lambda r: (
                not r["exact_name"],
                kind in ("studio", "publisher", "event") and r.get("type") not in (2, 3),
            )
        )
    if entity == "character":
        sid = getattr(args, "subject_id", None)
        hits = identities(result["items"], term, sid)
        for ident, names in () if getattr(args, "fail_fast", False) else EXTRA.items():
            if any(norm(term) == norm(n) for n in names) and not any(
                h["id"] == int(ident) for h in hits
            ):
                row = card("character", api("/v0/characters/" + ident))
                extra = identities([row], term, sid)
                if extra:
                    hits.extend(extra)
                    if not any(x["id"] == row["id"] for x in result["items"]):
                        result["items"].append(row)
        result["identities"] = hits
        if sid:
            result["subject_id"] = sid
            result["search_total"] = result.pop("total")
            result["items"] = [x for x in result["items"] if any(x["id"] == h["id"] for h in hits)]
            if len(hits) == 1:
                result["identity"] = hits[0]
        result["returned"] = len(result["items"])
    if kind == "game-character":
        result["scope"] = "角色候选，请用 related character ID subjects --type game 核实游戏关联。"
    if kind == "event":
        # The persons endpoint also returns fuzzy hits such as unrelated companies in the same city.
        result["raw_total"] = result.pop("total")
        result["raw_returned"] = result["returned"]

        def matches(row):
            names = [row.get("name"), row.get("name_cn")] + row.get("aliases", [])
            return any(norm(term) in norm(n) for n in names if isinstance(n, str))

        result["items"] = [row for row in result["items"] if matches(row)]
        result["returned"] = len(result["items"])
        result["scope"] = "仅当前页名称或别名包含关键词的展会或主办方候选。不能据此确认某届日期和场地。"
    return result


def details(args):
    path = f"/v0/{args.cmd}s/{args.id}"
    data = api(path)
    if data["id"] != args.id or not data.get("name"):
        raise ValueError("详情页 ID 或名称不匹配")
    return dict(card(args.cmd, data, True), source=API + path)


def related(args):
    target = args.relation[:-1]
    if args.entity == target and target != "subject":
        raise ValueError("请指定支持的关系，如 related person 10868 characters")
    path = f"/v0/{args.entity}s/{args.id}/{args.relation}"
    rows = api(path)
    if not isinstance(rows, list):
        raise ValueError("关系接口未返回列表")
    unfiltered = len(rows)
    if args.type:
        field = "type" if target == "subject" else "subject_type"
        if args.entity == "subject" and target != "subject":
            raise ValueError("作品的角色和制作人员列表不接受 --type 筛选")
        rows = [r for r in rows if r.get(field) == TYPES[args.type]]
    if args.match:
        keys = ("name", "name_cn", "staff", "relation", "subject_name", "subject_name_cn")
        rows = [
            r
            for r in rows
            if any(norm(args.match) in norm(str(r.get(k) or "")) for k in keys)
            or any(norm(args.match) in norm(a["name"]) for a in r.get("actors") or [])
        ]
    if args.job:
        rows = [r for r in rows if norm(r.get("staff") or r.get("relation") or "") == norm(args.job)]
    counts = Counter(r.get("staff") or r.get("relation") for r in rows)
    counts.pop(None, None)
    end = args.offset + args.limit
    items = [card(target, r) for r in rows[args.offset : end]]
    return {
        "source": API + path,
        "url": link(args.entity, args.id),
        "all_rows": unfiltered,
        "matched_rows": len(rows),
        "distinct_by": target + "_id",
        "distinct_ids": len({r["id"] for r in rows}),
        "relation_counts": counts,
        "offset": args.offset,
        "returned": len(items),
        "next_offset": end if end < len(rows) else None,
        "items": items,
    }


def episode(row):
    return dict(
        pick(row, "id", "ep", "sort", "name", "name_cn", "airdate", "duration", "type"),
        section=dict(enumerate(EP_TYPES)).get(row["type"], "未知"),
        url=link("ep", row["id"]),
    )


def episodes(args):
    params = dict(page(args), subject_id=args.id)
    if args.main:
        params["type"] = 0
    result = paged(api("/v0/episodes", params), episode)
    return dict(result, url=link("subject", args.id) + "/ep", source=API + "/v0/episodes")


def calendar(args):
    data = api("/calendar")
    if not isinstance(data, list) or len(data) != 7:
        raise ValueError("放送表格式异常")
    days = []
    for day in data:
        if args.weekday is not None and day["weekday"]["id"] != args.weekday:
            continue
        items = [
            dict(pick(s, "id", "name", "name_cn", "air_date"), url=link("subject", s["id"]))
            for s in day["items"]
        ]
        days.append({"day": day["weekday"]["cn"], "items": items})
    return {"url": "https://bgm.tv/calendar", "source": API + "/calendar", "days": days}


def collections(args):
    from acg_hunter.providers.bangumi import tracking

    token = None
    username = args.username
    if args.mine:
        from acg_hunter.providers.bangumi import bangumi_auth

        token = bangumi_auth.token()
        username = api("/v0/me", token=token)["username"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", username):
        raise ValueError("请提供有效的 Bangumi 账号标识")
    params = dict(page(args), subject_type=TYPES[args.type])
    if args.state:
        params["type"] = STATES[args.state]

    def brief(row):
        return dict(
            pick(row, "subject_id", "ep_status", "vol_status", "type"),
            **pick(row.get("subject") or {}, "name", "name_cn", "eps", "date"),
            state=tracking.LABELS[row["type"]],
            private=row.get("private"),
            url=link("subject", row["subject_id"]),
        )

    path = "/v0/users/" + quote(username, safe="") + "/collections"
    return dict(paged(api(path, params, token=token), brief), scope="mine" if args.mine else "public")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest="cmd", required=True)
    find = cmds.add_parser("search", help="搜索作品、角色、人物、公司、出版社或展会")
    find.add_argument("keyword")
    find.add_argument("--subject-id", type=int)
    find.add_argument("--kind", choices=KINDS, default="subject")
    rank = cmds.add_parser("rank")
    for name in ENTITIES:
        cmds.add_parser(name).add_argument("id", type=int)
    rel = cmds.add_parser("related", help="查询作品、角色、人物之间的关联，统计去重 ID")
    rel.add_argument("entity", choices=ENTITIES)
    rel.add_argument("id", type=int)
    rel.add_argument("relation", choices=("subjects", "characters", "persons"))
    rel.add_argument("--match")
    rel.add_argument("--job", help="精确匹配职务或关系，如 导演、原作、出版社、主角")
    eps = cmds.add_parser("episodes")
    eps.add_argument("id", type=int)
    eps.add_argument("--main", action="store_true")
    cmds.add_parser("calendar").add_argument("--weekday", type=int, choices=range(1, 8))
    col = cmds.add_parser("collections")
    account = col.add_mutually_exclusive_group(required=True)
    account.add_argument("--username")
    account.add_argument("--mine", action="store_true")
    col.add_argument("--state", choices=STATES)
    for cmd in (find, rank, rel, col):
        cmd.add_argument("--type", choices=TYPES, default="anime" if cmd in (rank, col) else None)
    for cmd in (find, rank, rel, eps, col):
        cmd.add_argument("--limit", type=int, default=50 if cmd is eps else 10)
        cmd.add_argument("--offset", type=int, default=0)
    from acg_hunter.providers.bangumi import community, indices, tracking

    personal = tracking.options(cmds)
    personal.update(indices.options(cmds))
    personal.update(community.options(cmds))
    args = p.parse_args()
    if not 1 <= getattr(args, "id", 1) <= 2147483647:
        p.error("需要有效的正整数 ID")
    if not 1 <= getattr(args, "limit", 1) <= 50 or getattr(args, "offset", 0) < 0:
        p.error("limit 范围为 1 到 50，offset 必须非负")
    actions = {
        "search": search,
        "rank": search,
        "related": related,
        "episodes": episodes,
        "calendar": calendar,
        "collections": collections,
    }
    actions.update(personal)
    result = actions.get(args.cmd, details)(args)
    result.update(checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("status") == "unverified":
        sys.exit(2)


def entry():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        main()
    except HTTPError as exc:
        print(
            json.dumps(dict(http_error(exc), error=f"HTTP {exc.code}")),
            file=sys.stderr,
        )
        sys.exit(1)
    except (OSError, ValueError, HTTPException, KeyError, TypeError, AttributeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    entry()
