"""Google 公式 → Bangumi + 萌娘百科 → Wikipedia + 百度百科 → Google 补查"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit

from acg_hunter.core.rate_limit import http_error
from acg_hunter.providers import baike, moegirl, wiki
from acg_hunter.providers.bangumi import bangumi
from acg_hunter.research.google_search import google


def source(call, key):
    try:
        result = call()
        return {"status": "candidates" if result[key] else "empty", **result}
    except HTTPError as e:
        return http_error(e)
    except (OSError, HTTPException, ValueError, TypeError, AttributeError, KeyError) as e:
        return {"status": "error", "reason": str(e)[:200]}


def official(term, limit):
    term = term.strip().removesuffix("公式").strip()
    if not term:
        raise ValueError("缺少官网检索词")
    data = google(term + " 公式", "ja", 10, allow_news=False)
    excluded = (
        "wikipedia.org",
        "baike.baidu.com",
        "moegirl.org.cn",
        "bgm.tv",
        "bangumi.tv",
        "chii.in",
        "fandom.com",
        "atwiki.jp",
        "dic.pixiv.net",
    )

    def eligible(item):
        host = urlsplit(item["url"]).hostname or ""
        return host and not any(host == d or host.endswith("." + d) for d in excluded)

    def priority(item):
        host = urlsplit(item["url"]).hostname or ""
        social = ("x.com", "twitter.com", "instagram.com", "youtube.com", "tiktok.com", "facebook.com")
        title = item["title"].lower()
        return (
            any(host == d or host.endswith("." + d) for d in social),
            not any(x in title for x in ("公式サイト", "公式ホームページ", "オフィシャル", "official")),
            "公式" not in title,
        )

    data["items"] = sorted(filter(eligible, data["items"]), key=priority)[:limit]
    data["scope"] = "unverified_official_candidates"
    return data


def pair(a, b):
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(source, *a)
        second = pool.submit(source, *b)
        return first.result(), second.result()


def lookup(args):
    stage = args.stage
    auto = stage == "auto"
    result = {"stage": stage}
    strict = getattr(args, "fail_fast", False)

    def stopped(name):
        row = result[name]
        if not strict:
            return False
        failed = row["status"] not in ("ok", "candidates", "empty", "unconfirmed")
        if row["status"] in ("ok", "candidates") and (row.get("items") or row.get("results")):
            return False
        result.update(
            stopped_at=name,
            next="check_source_error" if failed else "empty",
            checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        return True

    is_role = args.kind in ("character", "game-character")
    zh = args.zh_term or (args.wiki_term if args.lang == "zh" else None)
    if auto or stage == "official":
        title = args.official_term or (args.context.strip() if is_role else "") or args.keyword
        result["official"] = source(lambda: official(title, args.limit), "items")
        if stopped("official"):
            return result
    if auto or stage == "primary":

        def bg():
            return bangumi.search(args)

        def moe():
            return moegirl.search(zh or args.keyword, args.limit)

        if strict or (args.subject_id and not zh):
            result["bangumi"] = b = source(bg, "items")
            if stopped("bangumi"):
                return result
            if args.subject_id and not zh:
                zh = b.get("identity", {}).get("display")
            m = source(moe, "items")
        else:
            b, m = pair((bg, "items"), (moe, "items"))
        result.update(bangumi=b, moegirl=m)
        if b.get("identity"):
            result["identity"] = b["identity"]
        if stopped("moegirl"):
            return result
    if auto or stage == "secondary":
        names = list(dict.fromkeys(result.get("identity", {}).get("names", []) + args.alias))

        def wp():
            return wiki.search(
                args.lang,
                args.wiki_term or args.keyword,
                args.limit,
                args.kind,
                args.context,
                names,
                media_type=getattr(args, "type", None),
                fail_fast=strict,
            )

        def bd():
            if is_role and (args.zh_work or args.context.strip()):
                return baike.search_role(
                    zh or args.keyword, args.zh_work or args.context, () if strict else names
                )
            return baike.search(zh or args.keyword)

        if strict:
            result["wikipedia"] = source(wp, "results")
            if stopped("wikipedia"):
                return result
            result["baidu_baike"] = source(bd, "items")
            if stopped("baidu_baike"):
                return result
        else:
            w, d = pair((wp, "results"), (bd, "items"))
            result.update(wikipedia=w, baidu_baike=d)
    sources = [
        result[k] for k in ("official", "bangumi", "moegirl", "wikipedia", "baidu_baike") if k in result
    ]
    hits = any(row.get("items") or row.get("results") for row in sources)
    errors = any(row["status"] not in ("ok", "candidates", "empty", "unconfirmed") for row in sources)
    missing_work = is_role and not (args.context.strip() or args.zh_work)
    official_blocked = "retry_after_seconds" in result.get("official", {})
    if stage == "other" or (auto and not hits and not missing_work and not official_blocked):
        query = " ".join(
            dict.fromkeys(
                s.strip() for s in (args.keyword, args.wiki_term, zh, args.context) if s and s.strip()
            )
        )
        result["google"] = google(query, args.lang, args.limit, allow_news=not strict)
        if stopped("google"):
            return result
        result["next"] = "google"
    elif hits:
        result["next"] = "verify_candidates"
    elif missing_work and (auto or stage == "secondary"):
        result["next"] = "identify_work"
    else:
        result["next"] = "check_source_error" if errors else "empty"
    result["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return result


def entry():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("keyword", help="Bangumi 检索词，默认也用于维基百科")
    p.add_argument("--kind", choices=bangumi.KINDS, default="subject")
    p.add_argument("--lang", choices=wiki.LANGS, default="zh")
    p.add_argument("--fail-fast", action="store_true", help="串行查询，首个失败或无结果即停止")
    p.add_argument("--type", choices=bangumi.TYPES, help="仅作品搜索接受媒体分类")
    p.add_argument("--wiki-term", help="维基百科对应语种名称")
    p.add_argument("--context", "--work", default="", help="维基限定词，如原作、职务、场馆所在城市")
    p.add_argument("--subject-id", type=int)
    p.add_argument(
        "--stage",
        choices=("auto", "official", "primary", "secondary", "other"),
        default="auto",
        help="auto 依次查询官网候选及两组资料站，均无候选时补查 Google。单阶段不重复前序查询",
    )
    p.add_argument("--official-term", help="官网检索用日文原名，角色优先用所属作品名")
    p.add_argument("--zh-term", help="萌娘百科和百度百科用中文名")
    p.add_argument("--zh-work", help="角色所属作品中文名，供百度百科识别义项")
    p.add_argument("--alias", action="append", default=[], help="已核实的角色别名，可重复传入")
    p.add_argument("--limit", type=int, default=5)
    p.set_defaults(cmd="search", offset=0)
    args = p.parse_args()
    args.keyword = args.keyword.strip()
    if (
        not args.keyword
        or not 1 <= args.limit <= 10
        or (args.wiki_term is not None and not args.wiki_term.strip())
    ):
        p.error("检索词不能为空，limit 需介于 1 与 10 之间")
    if args.type and args.kind != "subject":
        p.error("只有作品能在搜索阶段限制媒体类型，角色请查询关联作品")
    if args.subject_id is not None and (
        args.subject_id <= 0 or args.kind not in ("character", "game-character")
    ):
        p.error("需要角色类别和有效作品 ID")
    if any(
        v is not None and not v.strip()
        for v in [args.official_term, args.zh_term, args.zh_work, *args.alias]
    ):
        p.error("名称不能为空")
    output = lookup(args)
    print(json.dumps(output, ensure_ascii=False, indent=2))
    failed = (
        "stopped_at" in output
        or output["next"] == "check_source_error"
        or (output["next"] == "google" and output["google"]["status"] not in ("ok", "news_only"))
    )
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    entry()
