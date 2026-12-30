"""Book discovery and adapters. Public catalogues do not imply download permission."""

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from unicodedata import normalize
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlsplit
from uuid import UUID

from acg_hunter.core.rate_limit import guard, http_error
from acg_hunter.downloaders import dmhy
from acg_hunter.downloaders.transfer import ERRORS, EXT, read
from acg_hunter.providers.bangumi import bangumi
from acg_hunter.research.google_search import google

DEX = "https://api.mangadex.org"
NAROU = "https://api.syosetu.com/novelapi/api/?"
LANG = {"zh": "zh", "zh-hans": "zh", "zh-hant": "zh-hk", "ja": "ja", "en": "en", "fr": "fr"}


def error(exc):
    if isinstance(exc, HTTPError):
        return http_error(exc)
    return dict(
        status="error", reason=str(exc)[:180] if type(exc) is ValueError else type(exc).__name__
    )


def group(fetch):
    try:
        rows = fetch()
        return dict(status="candidates" if rows else "empty", items=rows)
    except ERRORS as exc:
        return error(exc)


def norm(s):
    return "".join(c for c in normalize("NFKC", s).casefold() if c.isalnum())


def narou(**query):
    with guard(NAROU):
        data = json.loads(read(NAROU + urlencode(dict(out="json", **query))))
    if not isinstance(data, list) or not data or "allcount" not in data[0]:
        raise ValueError("未取得小说目录")
    return [
        dict(
            title=x["title"],
            author=x["writer"],
            ncode=x["ncode"].lower(),
            episodes=x["general_all_no"],
            updated=x.get("updated_at"),
            short=x["novel_type"] == 2,
            edition="日文网络版",
            url=f"https://ncode.syosetu.com/{x['ncode'].lower()}/",
        )
        for x in data[1:]
    ]


def dex(path, **query):
    with guard(DEX):
        data = json.loads(read(DEX + path + ("?" + urlencode(query, doseq=True) if query else "")))
    if data.get("result") != "ok":
        raise ValueError("未取得 MangaDex 数据")
    return data


def uid(raw):
    return str(UUID(raw))


def manga_search(title, limit):
    out = []
    for row in dex("/manga", title=title, limit=limit, **{"includes[]": ["author", "artist"]})["data"]:
        attrs = row["attributes"]
        titles = {k: v for t in attrs["altTitles"] + [attrs["title"]] for k, v in t.items()}
        names = [
            x["attributes"]["name"]
            for x in row["relationships"]
            if x["type"] in ("author", "artist") and x.get("attributes")
        ]
        out.append(
            dict(
                id=row["id"],
                title=next(iter(attrs["title"].values())),
                titles={k: titles[k] for k in ("ja", "zh", "zh-hk", "en", "ja-ro") if k in titles},
                authors=list(dict.fromkeys(names)),
                languages=attrs.get("availableTranslatedLanguages"),
                url="https://mangadex.org/title/" + row["id"],
            )
        )
    return out


def bgm(args):
    query = SimpleNamespace(
        cmd="search", keyword=args.title, kind="subject", type="book", limit=20, offset=0
    )
    rows = bangumi.search(query)["items"]
    label = "漫画" if args.kind == "manga" else "小说"
    result = []
    for row in rows:
        if row.get("platform") and label not in row["platform"]:
            continue
        names = [row.get("name", ""), row.get("name_cn", ""), *row.get("aliases", [])]
        exact = norm(args.title) in {norm(n) for n in names if n}
        result.append(
            dict(
                bangumi.pick(row, "id", "name", "name_cn", "platform", "volumes", "date", "url"),
                exact=exact,
            )
        )
    return sorted(result, key=lambda r: not r["exact"])[: args.limit]


def search(args):
    title = args.title.strip()
    if not norm(title):
        raise ValueError("请填写书名")
    term = args.original or title
    medium = "漫画" if args.kind == "manga" else "ライトノベル"
    vol = f"第{args.volume}巻" if args.volume else ""
    query = " ".join(x for x in (term, args.author, medium, vol, "公式") if x)
    result = {
        "title": title,
        "kind": args.kind,
        "language": args.lang,
        "volume": args.volume,
        "author": args.author,
    }
    if not args.no_google:
        result["official_candidates"] = google(query, "ja", args.limit, allow_news=False)
    result["bangumi"] = group(lambda: bgm(args))
    matches = {r["name"] for r in result["bangumi"].get("items", []) if r["exact"] and r.get("name")}
    if not args.original and len(matches) == 1:
        term = next(iter(matches))
    result["catalog_term"] = term
    if args.kind == "manga":
        name = "mangadex"

        def fetch():
            return manga_search(term, 20)
    else:
        name = "narou"

        def fetch():
            return narou(word=term, title=1, lim=20)

    result[name] = group(fetch)
    if name == "narou" and args.lang != "ja":
        result["edition_note"] = "日语网络版仅用于核对，请另查目标语种的出版或授权下载页。"
    rows = result[name].get("items", [])
    for row in rows:
        if name == "mangadex":
            row["language_listed"] = LANG[args.lang] in (row["languages"] or [])
        row["title_match"] = norm(term) in {
            norm(s) for s in [row["title"], *row.get("titles", {}).values()]
        }
        if args.author:
            row["author_match"] = any(
                norm(args.author) == norm(n) for n in row.get("authors", [row.get("author", "")])
            )
    rows.sort(
        key=lambda r: (
            not r.get("author_match", True),
            not r["title_match"],
            not r.get("language_listed", False),
        )
    )
    del rows[args.limit :]
    if not args.no_google and args.files and "retry_after_seconds" not in result["official_candidates"]:
        q = " ".join(
            x
            for x in (
                term,
                args.author,
                medium,
                vol,
                "(filetype:pdf OR filetype:epub OR ダウンロード)",
                "公式",
            )
            if x
        )
        lang = "zh" if args.lang.startswith("zh") else args.lang
        if lang != "ja":
            words = {
                "zh": ("漫画", "轻小说", "官方 下载"),
                "en": ("manga", "light novel", "official download"),
                "fr": ("manga", "light novel", "éditeur télécharger"),
            }[lang]
            q = " ".join(
                x
                for x in (
                    title,
                    args.author,
                    words[1 if args.kind == "novel" else 0],
                    (("第" + args.volume + "卷") if lang == "zh" else ("Vol. " + args.volume))
                    if args.volume
                    else "",
                    words[2],
                    "(PDF OR EPUB)",
                )
                if x
            )
        result["file_candidates"] = google(q, lang, args.limit, allow_news=False)
    enabled = getattr(args, "dmhy", None)
    if enabled or (enabled is None and args.files):
        try:
            result["dmhy"] = dmhy.search(title, args.kind, args.limit)
            if result["dmhy"]["status"] == "empty" and norm(term) != norm(title):
                result["dmhy_original"] = dmhy.search(term, args.kind, args.limit)
        except ERRORS as exc:
            result["dmhy_original" if "dmhy" in result else "dmhy"] = error(exc)
    if not any(isinstance(v, dict) and v.get("items") for v in result.values()):
        result["status"] = (
            "error"
            if any("retry_after_seconds" in v for v in result.values() if isinstance(v, dict))
            or all(v.get("status") == "error" for v in result.values() if isinstance(v, dict))
            else "empty"
        )
    result["next"] = "核对作者、版本与卷话。搜索结果仅供筛选，不能据此判断下载权限。"
    return result


def chapter_info(row):
    data = row["attributes"]
    series = next((r["id"] for r in row["relationships"] if r["type"] == "manga"), None)
    return dict(
        id=row["id"],
        series=series,
        chapter=data.get("chapter"),
        volume=data.get("volume"),
        title=data.get("title"),
        lang=data["translatedLanguage"],
        pages=data.get("pages"),
        external=data.get("externalUrl"),
        unavailable=data.get("isUnavailable"),
        url="https://mangadex.org/chapter/" + row["id"],
    )


def chapters(a):
    q = {
        "limit": a.limit,
        "offset": a.offset,
        "translatedLanguage[]": LANG[a.lang],
        "order[volume]": "asc",
        "order[chapter]": "asc",
    }
    if a.volume:
        q["volume[]"] = a.volume
    if a.chapter:
        q["chapter[]"] = a.chapter
    data = dex("/chapter", manga=uid(a.series), **q)
    rows = [chapter_info(r) for r in data["data"]]
    end = a.offset + len(rows)
    rows = [
        r
        for r in rows
        if r["series"] == uid(a.series)
        and r["lang"] == LANG[a.lang]
        and (not a.volume or r["volume"] == a.volume)
        and (not a.chapter or r["chapter"] == a.chapter)
    ]
    return dict(
        items=rows,
        reported_total=data["total"],
        status="candidates" if rows else "empty",
        next_offset=end if data["data"] and end < data["total"] else None,
    )


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.href = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, s):
        if self.href:
            self.label.append(s)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join("".join(self.label).split())[:160]))
            self.href = None


def inspect(url):
    if urlsplit(url).hostname == "share.dmhy.org":
        return dmhy.detail(url)
    from acg_hunter.downloaders.transfer import open_url

    with open_url(url) as r:
        if r.headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
            raise ValueError("请用 file 命令探测直链")
        data = r.read(4000001)
        if len(data) > 4000000:
            raise ValueError("页面过大")
        charset = r.headers.get_content_charset() or "utf-8"
        base = r.url
    p = Links()
    p.feed(data.decode(charset, "replace"))
    seen = set()
    out = []
    for href, label in p.links:
        link = urljoin(base, href)
        parsed = urlsplit(link)
        if parsed.scheme != "https" or parsed.username or not parsed.hostname or link in seen:
            continue
        ext = Path(parsed.path).suffix.lower()
        if ext not in EXT and not re.search(
            r"下载|下載|ダウンロード|download|EPUB|PDF|CBZ", label, re.I
        ):
            continue
        seen.add(link)
        out.append(
            dict(
                label=label,
                url=link,
                format=ext or None,
                possible_sample=bool(
                    re.search("sample|preview|試し読み|試読|试读|体験", label + " " + parsed.path, re.I)
                ),
            )
        )
    return dict(
        status="candidates" if out else "empty",
        items=out[:50],
        scope="公开页面提供的链接，内容与授权待核实",
    )
