#!/usr/bin/env python3
"""Read-only Wikipedia Action API client for ACG Hunter. Python 3.11+."""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from unicodedata import normalize
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from acg_hunter import USER_AGENT
from acg_hunter.core.rate_limit import guard, http_error

LANGS = ("zh", "ja", "en", "fr")
HINTS = {
    "subject": "作品|アニメ|漫画|小説|小说|ゲーム|動畫|动画|anime|manga|novel|game|roman|jeu",
    "character": "角色|登場人物|登场人物|キャラクター|character|personnage|架空",
    "game-character": "遊戲角色|游戏角色|ゲーム|キャラクター|game character|jeu vidéo|personnage",
    "studio": "动画制作|動畫製作|アニメ制作|アニメーション|animation|studio",
    "publisher": "出版|書店|书店|文庫|文库|publisher|publishing|édition|éditeur",
    "person": "人物|生まれ|出生|born|né[e]? ",
    "industry": "監督|导演|導演|脚本|作画|原画|製作|制片|アニメーター|director|animator|réalisateur",
    "mangaka": "漫畫家|漫画家|マンガ家|mangaka|manga artist|dessinateur",
    "seiyu": "声優|聲優|声优|配音|voice act|doubleur|doublage|comédienne|seiyū",
    "event": "展会|展會|動漫展|动漫展|動漫節|動漫祭|博览会|嘉年华|即売会|見本市|イベント|convention|expo|salon|festival",
}


class Text(HTMLParser):
    """Keep headings, table cells and note markers. Ignore script and CSS content."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = None

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in ("script", "style", "noscript"):
            self.skip = tag
        elif tag in ("p", "div", "br", "li", "tr", "dt", "dd", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None
        elif not self.skip and tag in (
            "p",
            "div",
            "li",
            "tr",
            "dt",
            "dd",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
        ):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def plaintext(html):
    parser = Text()
    parser.feed(html)
    parser.close()
    lines = (re.sub(r"\s+", " ", line).strip() for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def site(lang):
    return f"https://{lang}.wikipedia.org"


def request(lang, **params):
    query = urlencode(dict(format="json", formatversion=2, **params))
    req = Request(site(lang) + "/w/api.php?" + query, headers={"User-Agent": USER_AGENT})
    with guard(site(lang)), urlopen(req, timeout=18) as response:
        data = json.load(response)
    if "error" in data:
        error = data["error"]
        raise ValueError(f"{error.get('code')} - {error.get('info')}")
    return data


def candidates(lang, term, limit, kind=None, context=""):
    # Context narrows the search. Description matches only reorder candidates.
    term = normalize("NFKC", term)
    if lang == "ja" and kind in ("person", "industry", "seiyu", "mangaka"):
        term = re.sub(r"(?<=[ぁ-ヿ一-龯])\s+(?=[ぁ-ヿ一-龯])", "", term)
    query = (term + " " + context.strip()).strip()
    data = request(
        lang,
        action="query",
        generator="search",
        gsrnamespace=0,
        gsrsearch=query,
        gsrlimit=max(8, limit) if kind else limit,
        gsrprop="snippet",
        prop="description|pageprops|info",
        inprop="url",
        ppprop="disambiguation|wikibase_item",
    )
    if "query" not in data and "batchcomplete" not in data:
        raise ValueError("未收到有效的维基百科搜索结果")
    rows = data.get("query", {}).get("pages", [])

    def order(row):
        title = row["title"]
        exact = title.casefold() == term.casefold()
        evidence = (
            title + " " + (row.get("description") or "") + " " + plaintext(row.get("snippet", ""))
        )
        hint = bool(kind and re.search(HINTS[kind], evidence, re.I))
        ambiguous = "disambiguation" in row.get("pageprops", {})
        return (ambiguous, not exact, not hint, row["index"]) if kind else (row["index"],)

    entries = []
    for row in sorted(rows, key=order)[:limit]:
        props = row.get("pageprops", {})
        entries.append(
            {
                "title": row["title"],
                "page_id": row["pageid"],
                "url": row["canonicalurl"],
                "description": row.get("description"),
                "wikidata": props.get("wikibase_item"),
                "disambiguation": "disambiguation" in props,
                "snippet": plaintext(row.get("snippet", "")),
            }
        )
    return {"query": query, "intent": kind, "count": len(entries), "results": entries}


def compact(value):
    if sys.platform == "win32" and value:
        import ctypes

        buf = ctypes.create_unicode_buffer(2 * len(value) + 2)
        if ctypes.windll.kernel32.LCMapStringW(0x804, 0x02000000, value, -1, buf, len(buf)):
            value = buf.value
    return re.sub(r"[\W_]+", "", normalize("NFKC", value)).casefold()


ANIME_SUFFIX = re.compile(r"\s*[(（](?:電視|电视|TV)?(?:動畫|动画)[)）]$", re.I)


def anime_titles(term):
    base = ANIME_SUFFIX.sub("", term.strip()).strip()
    if not base or "|" in base or "#" in base:
        raise ValueError("请指定一个有效的动画作品名")
    return "|".join([base + " (" + s + ")" for s in ("電視動畫", "电视动画", "動畫", "动画")] + [base])


def anime_pages(data):
    pages = [
        p
        for p in data["query"]["pages"]
        if p.get("ns") == 0
        and "pageid" in p
        and not p.get("missing")
        and not p.get("invalid")
        and "disambiguation" not in p.get("pageprops", {})
    ]

    def priority(page):
        suffix = ANIME_SUFFIX.search(page["title"])
        if not suffix:
            return 2
        return 0 if re.search("電視|电视|TV", suffix.group(), re.I) else 1

    return sorted(pages, key=priority)


def anime_search(term, limit):
    data = request(
        "zh",
        action="query",
        titles=anime_titles(term),
        redirects=1,
        converttitles=1,
        prop="description|info|pageprops",
        inprop="url",
        ppprop="disambiguation|wikibase_item",
    )
    rows = anime_pages(data)
    if rows and ANIME_SUFFIX.search(rows[0]["title"]):
        rows = [row for row in rows if ANIME_SUFFIX.search(row["title"])]
    entries = [
        dict(
            title=p["title"],
            page_id=p["pageid"],
            url=p["canonicalurl"],
            description=p.get("description"),
            wikidata=p.get("pageprops", {}).get("wikibase_item"),
            disambiguation=False,
            snippet="",
            anime_subpage=bool(ANIME_SUFFIX.search(p["title"])),
        )
        for p in rows[:limit]
    ]
    result = dict(query=term, intent="subject", media_type="anime", count=len(entries), results=entries)
    if entries and not entries[0]["anime_subpage"]:
        result["status"] = "unconfirmed"
        result["warning"] = "未定位独立动画分条，须核对主条目动画章节"
    return result


def search(lang, term, limit, kind=None, context="", aliases=(), *, media_type=None, fail_fast=False):
    if (
        lang == "zh"
        and kind in (None, "subject")
        and (
            media_type == "anime"
            or (
                not media_type
                and re.fullmatch(r"(?:电视|電視|TV)?\s*(?:动画|動畫|anime)", context.strip(), re.I)
            )
        )
    ):
        return anime_search(term, limit)
    if kind not in ("character", "game-character"):
        return candidates(lang, term, limit, kind, context)
    work = context.strip()
    suffix = {"zh": "角色列表", "ja": "の登場人物", "en": " characters", "fr": " personnages"}[lang]
    steps = [("character", term)]
    if work and not fail_fast:
        steps.extend([("work", work), ("list", work + suffix)])
    log = []
    name, series = compact(term), compact(work)
    variants = {name} | {compact(n) for n in aliases if len(compact(n)) >= 2}
    if not name or (work and not series):
        raise ValueError("请提供有效角色名及作品名")
    for stage, query in steps:
        d = candidates(lang, query, max(8, limit))
        rows = [x for x in d["results"] if not x["disambiguation"]]
        log.append(dict(stage=stage, query=query, candidates=len(rows)))
        d.update(intent=kind, attempts=log, work=work)
        if not work:
            d.update(results=rows[:limit], count=len(rows[:limit]), needs_work_if_unmatched=True)
            return d

        def suitable(row):
            title = compact(row["title"])
            if stage == "character":
                return any(n in title for n in variants) and (
                    series in compact(title + (row["description"] or "") + row["snippet"])
                    or title in variants
                )
            is_list = any(
                k in title
                for k in (
                    "角色列表",
                    "登場人物",
                    "登场人物",
                    "characters",
                    "personnages",
                    "角色一览",
                    "角色一覽",
                )
            )
            return series in title and (
                is_list if stage == "list" else (not is_list and title.startswith(series))
            )

        eligible = [x for x in rows if suitable(x)]
        eligible.sort(
            key=lambda x: compact(x["title"]) != (series if stage == "work" else compact(query))
        )
        for row in eligible[: 1 if fail_fast else 2]:
            parsed = request(
                lang, action="parse", pageid=row["page_id"], prop="text|revid", disableeditsection=1
            )["parse"]
            body = plaintext(parsed["text"])
            if not body:
                raise ValueError("未取得有效正文")
            needles = {series} if stage == "character" else variants
            hit = next(
                (line for line in body.splitlines() if any(n in compact(line) for n in needles)), None
            )
            if hit is None:
                continue
            row.update(
                evidence=hit[:450], permalink=site(lang) + "/w/index.php?oldid=" + str(parsed["revid"])
            )
            d.update(stage=stage, results=[row], count=1)
            return d
    d.update(stage="unconfirmed", results=[], count=0)
    return d


def sections(lang, revision):
    parsed = request(lang, action="parse", oldid=revision, prop="tocdata|revid")["parse"]
    if parsed["revid"] != revision:
        raise ValueError("条目版本不匹配")
    return [
        {
            "index": str(s["index"]),
            "heading": plaintext(s["line"]),
            "anchor": s["anchor"],
            "level": s["tocLevel"],
        }
        for s in parsed["tocdata"].get("sections", [])
    ]


def read(args):
    lang = args.lang
    target = {"pageids": args.page_id} if args.page_id else {"titles": args.title}
    anime = lang == "zh" and getattr(args, "type", None) == "anime" and not args.page_id
    if anime:
        target = {"titles": anime_titles(args.title), "exlimit": 5}
    data = request(
        lang,
        action="query",
        **target,
        redirects=1,
        converttitles=1,
        prop="info|extracts|pageprops|langlinks",
        inprop="url",
        exintro=1,
        explaintext=1,
        ppprop="disambiguation|wikibase_item",
        lllimit=500,
    )
    query = data["query"]
    if anime:
        pages = anime_pages(data)
        if not pages:
            raise ValueError("未找到可核对的动画条目")
        page = pages[0]
    else:
        if len(query["pages"]) != 1:
            raise ValueError("请每次指定一个有效条目")
        page = query["pages"][0]
    if page.get("missing") or page.get("invalid") or page.get("ns") != 0:
        raise ValueError("找不到对应的百科正文，请在同一语种重新搜索")
    rev = page["lastrevid"]
    props = page.get("pageprops", {})
    result = {
        "title": page["title"],
        "page_id": page["pageid"],
        "url": page["canonicalurl"],
        "revision": rev,
        "permalink": f"{site(lang)}/w/index.php?oldid={rev}",
        "disambiguation": "disambiguation" in props,
        "wikidata": props.get("wikibase_item"),
        "languages": {
            item["lang"]: item["title"] for item in page.get("langlinks", []) if item["lang"] in LANGS
        },
    }
    if anime:
        result["anime_subpage"] = bool(ANIME_SUFFIX.search(page["title"]))
        if not result["anime_subpage"]:
            result["warning"] = "未定位独立动画分条，须在主条目中核对动画章节和制作信息"
    if query.get("redirects"):
        result["redirects"] = query["redirects"]
    if args.revision is not None and rev != args.revision:
        raise ValueError("页面已更新，请重新核对目录和章节编号")
    text = page.get("extract", "")
    result["scope"] = "intro"
    if args.find:
        # Character lists and event histories often exist only in a parent article.
        parsed = request(lang, action="parse", oldid=rev, prop="text|revid", disableeditsection=1)[
            "parse"
        ]
        if parsed["revid"] != rev or parsed["pageid"] != page["pageid"]:
            raise ValueError("检索正文与条目版本不匹配")
        lines = plaintext(parsed["text"]).splitlines()
        if not lines:
            raise ValueError("未取得条目正文")

        def fold(s):
            return re.sub(r"\s+", "", normalize("NFKC", s)).casefold()

        term = fold(args.find)
        hits = [i for i, line in enumerate(lines) if term in fold(line)]
        nearby = sorted({n for hit in hits for n in range(max(0, hit - 1), min(len(lines), hit + 3))})
        text = "\n".join(
            ("…\n" if k and i > nearby[k - 1] + 1 else "") + lines[i] for k, i in enumerate(nearby)
        )
        result.update(scope="matching_lines", query=args.find, matched_lines=len(hits))
    elif args.toc or args.section is not None:
        toc = sections(lang, rev)
        if args.toc:
            result["sections"] = toc
        else:
            matches = (
                [s for s in toc if s["index"] == args.section]
                if args.section.isdigit()
                else [s for s in toc if s["heading"] == args.section]
            )
            if args.section == "0":
                matches = [{"index": "0", "heading": page["title"], "anchor": ""}]
            if len(matches) != 1 or not matches[0]["index"].isdigit():
                raise ValueError("找不到唯一的可读章节，请用 --toc 核对数字 index")
            section = matches[0]
            parsed = request(
                lang,
                action="parse",
                oldid=rev,
                section=section["index"],
                prop="text|revid",
                disableeditsection=1,
            )["parse"]
            if parsed["revid"] != rev or parsed["pageid"] != page["pageid"]:
                raise ValueError("章节与条目版本不匹配")
            result.update(scope="section", section=section)
            if section["anchor"]:
                result["permalink"] += "#" + quote(section["anchor"], safe="")
            text = plaintext(parsed["text"])
    if not text and not args.toc and not args.find:
        raise ValueError("没有提取到正文，请核对目录或在原页面查阅")
    if args.offset and args.offset >= len(text):
        raise ValueError("起始位置超出正文长度")
    end = args.offset + args.chars
    result.update(
        text=text[args.offset : end],
        offset=args.offset,
        total_chars=len(text),
        next_offset=end if end < len(text) else None,
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("search", help="搜索候选条目")
    find.add_argument("term")
    find.add_argument("--fail-fast", action="store_true")
    find.add_argument("--alias", action="append", default=[])
    find.add_argument("--limit", type=int, default=5)
    find.add_argument("--kind", choices=HINTS, help="检索意图，用于候选排序，仍需核对正文")
    find.add_argument("--context", "--work", default="", help="附加作品、职务、展会举办地等限定词")
    article = commands.add_parser("read", help="读取条目导言、目录或指定章节")
    article.add_argument("title", nargs="?")
    article.add_argument("--page-id", type=int, help="当前语种的数字页面 ID")
    mode = article.add_mutually_exclusive_group()
    mode.add_argument("--toc", action="store_true")
    mode.add_argument("--section", help="目录中的 index 或完整章节名，0 表示导言和信息框")
    mode.add_argument("--find", help="按字面匹配整篇条目并返回相邻行，如角色、作品名或举办城市")
    article.add_argument("--revision", type=int, help="核对当前修订号，变化时停止")
    article.add_argument("--offset", type=int, default=0)
    article.add_argument("--chars", type=int, default=4000)
    for p in (find, article):
        p.add_argument("--type", choices=["anime"], help="中文作品优先定位动画分条")
        p.add_argument("--lang", choices=LANGS, required=True)
    args = parser.parse_args()
    if args.command == "search":
        if not args.term.strip() or not 1 <= args.limit <= 20:
            parser.error("请提供关键词，--limit 范围是 1 到 20")
        if args.type and args.kind not in (None, "subject"):
            parser.error("--type 仅限作品")
        output = search(
            args.lang,
            args.term.strip(),
            args.limit,
            args.kind,
            args.context,
            args.alias,
            media_type=args.type,
            fail_fast=args.fail_fast,
        )
    else:
        if args.find is not None and not args.find.strip():
            parser.error("--find 关键词不能为空")
        if (args.title is None) == (args.page_id is None):
            parser.error("请提供一个条目标题或 --page-id")
        if args.title is not None and (
            not args.title.strip() or "|" in args.title or "#" in args.title
        ):
            parser.error("请提供单个条目名，章节另用 --section 指定")
        if args.page_id is not None and args.page_id <= 0:
            parser.error("页面 ID 必须为正整数")
        if args.offset < 0 or not 1 <= args.chars <= 16000:
            parser.error("起始位置不能为负数，--chars 范围是 1 到 16000")
        output = read(args)
    output.update(lang=args.lang, checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    print(json.dumps(output, ensure_ascii=False, indent=2))
    if getattr(args, "fail_fast", False) and (
        not output["results"] or output.get("status") == "unconfirmed"
    ):
        sys.exit(1)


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
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    entry()
