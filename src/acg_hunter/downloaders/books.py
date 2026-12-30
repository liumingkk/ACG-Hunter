"""Search for books, resolve an edition, and save explicitly selected files."""

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from html import escape
from html.parser import HTMLParser
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from acg_hunter.downloaders import dmhy
from acg_hunter.downloaders import sources as s
from acg_hunter.downloaders import transfer as tx


def target(a, default):
    if a.save and (not a.dest or not a.authorized):
        raise ValueError("写入需指定 --dest 并核实下载许可后加 --authorized")
    if not a.dest:
        return None
    return tx.paths(a.dest, a.name or default)


def file(a):
    if not a.name:
        raise ValueError("直链请用 --name 指定含扩展名的文件名")
    tx.filename(a.name)
    if a.sha256 and not re.fullmatch(r"[a-fA-F0-9]{64}", a.sha256):
        raise ValueError("需要 64 位 SHA-256")
    return tx.direct(a.url, target(a, a.name), a.workers, a.sha256, a.save)


def manga(a):
    ident = s.uid(a.chapter_id)
    row = s.chapter_info(s.dex("/chapter/" + ident)["data"])
    if row["id"] != ident or not row["series"]:
        raise ValueError("无法核实漫画来源")
    for key, expected in (
        ("series", s.uid(a.series) if a.series else None),
        ("volume", a.volume),
        ("chapter", a.chapter),
        ("lang", s.LANG.get(a.lang)),
    ):
        if expected is not None and row[key] != expected:
            raise ValueError("漫画作品、卷话或语言与指定条件不符")
    if row["external"] or row["unavailable"] or not row["pages"]:
        return dict(status="external_or_unavailable", chapter=row)
    series = s.dex("/manga/" + s.uid(row["series"]))["data"]
    if series["id"] != row["series"]:
        raise ValueError("漫画条目不匹配")
    title = next(iter(series["attributes"]["title"].values()))
    name = f"{title[:80]} - v{row['volume'] or '_'} ch{row['chapter'] or ident[:8]} [{row['lang']}].cbz"
    out = target(a, name)
    if out and out.suffix.lower() != ".cbz":
        raise ValueError("漫画请使用 .cbz 文件名")
    if not a.save:
        return dict(status="preview", title=title, chapter=row, filename=tx.filename(a.name or name))
    server = s.dex("/at-home/server/" + ident)
    base = server["baseUrl"].rstrip("/")
    p = urlsplit(base)
    if p.scheme != "https" or not (p.hostname or "").endswith((".mangadex.network", ".mangadex.org")):
        raise ValueError("未核实的图片服务，停止下载")
    data = server["chapter"]
    files = data["data"]
    if not 0 < len(files) == row["pages"] <= 1000 or not re.fullmatch("[a-fA-F0-9]+", data["hash"]):
        raise ValueError("章节页数不一致，请重新核实")
    with tx.staging(out, "manga:" + ident + data["hash"] + str(files)) as folder:
        size = 0
        with ZipFile(folder / "ready", "w") as z:
            for i, item in enumerate(files, 1):
                if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:jpg|jpeg|png|webp)", item, re.I):
                    raise ValueError("无效的页面名称")

                def download(path):
                    buf = tx.read(base + "/data/" + data["hash"] + "/" + item, 32 * 1024**2)
                    tx.image_type(buf)
                    path.write_bytes(buf)
                    time.sleep(0.35)

                part = tx.checkpoint(folder, i, download)
                size += part.stat().st_size
                if size > tx.MAX:
                    raise ValueError("单话超出 2 GiB 上限")
                z.write(part, f"{i:04}" + tx.image_type(part.read_bytes()))
        return dict(tx.publish(folder, out), pages=len(files), source=row["url"], title=title)


def volume(a):
    a.limit = 100
    a.offset = 0
    a.chapter = None
    if not a.volume.strip():
        raise ValueError("请选择明确的卷号")
    page = s.chapters(a)
    rows = page["items"]
    if page["next_offset"] is not None or len(rows) != page["reported_total"] or not rows:
        return dict(
            status="select_chapters",
            reason="未得到完整、匹配的目录，请用 chapters 分页核对",
            items=rows,
        )
    series = s.dex("/manga/" + s.uid(a.series))["data"]
    if series["id"] != s.uid(a.series):
        raise ValueError("作品不一致")
    title = next(iter(series["attributes"]["title"].values()))
    plan = dict(
        title=title,
        series=series["id"],
        language=a.lang,
        volume=a.volume,
        items=rows,
        scope="仅来源列出的卷内章节，不能证明与出版卷完整一致",
    )
    numbers = [r["chapter"] for r in rows]
    if (
        len(set(numbers)) != len(rows)
        or not all(numbers)
        or len(rows) > 50
        or any(r["external"] or r["unavailable"] or not r["pages"] for r in rows)
    ):
        return dict(
            plan,
            status="select_chapters",
            reason="有多译本、缺号、外链、不可读或超过 50 话，请逐话选择",
        )
    plan["pages"] = sum(r["pages"] for r in rows)
    code = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()[:16]
    if not a.save:
        return dict(plan, status="preview", plan=code)
    if code != a.plan or not a.dest or not a.authorized:
        raise ValueError("需指定下载目录、核实许可并提供本次卷目录的 --plan 预览码")
    tasks = []
    for row in rows:
        filename = f"{title[:80]} - v{a.volume} ch{row['chapter']} [{row['lang']}] {row['id'][:8]}.cbz"
        tx.paths(a.dest, filename)
        tasks.append(
            SimpleNamespace(
                chapter_id=row["id"],
                series=a.series,
                volume=a.volume,
                chapter=row["chapter"],
                lang=a.lang,
                save=True,
                dest=a.dest,
                authorized=True,
                name=filename,
            )
        )
    done = []
    for task in tasks:
        try:
            result = manga(task)
            if result["status"] != "saved":
                raise ValueError("本话已不可读")
            done.append(result)
        except tx.ERRORS as exc:
            return dict(
                status="partial", completed=done, stopped_at=task.chapter_id, error=s.error(exc)
            )
    return dict(
        status="saved", completed=done, bytes=sum(r["bytes"] for r in done), scope=plan["scope"]
    )


class Body(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = self.skip = 0
        self.parts = []
        self.heading = []
        self.title_tag = None

    def handle_starttag(self, tag, attrs):
        classes = dict(attrs).get("class", "").split()
        if "p-novel__title" in classes:
            self.title_tag = tag
        if tag == "div" and (
            self.depth
            or (
                "js-novel-text" in classes
                and "p-novel__text" in classes
                and not any(c.startswith("p-novel__text--") for c in classes)
            )
        ):
            self.depth += 1
        if self.depth and tag in ("rt", "rp", "script", "style"):
            self.skip += 1
        if self.depth and tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == self.title_tag:
            self.title_tag = None
        if not self.depth:
            return
        if tag in ("rt", "rp", "script", "style"):
            self.skip = max(0, self.skip - 1)
        if tag == "div":
            self.depth -= 1
        if tag == "p":
            self.parts.append("\n")

    def handle_data(self, text):
        if self.title_tag:
            self.heading.append(text)
        if self.depth and not self.skip:
            self.parts.append(text)


def chapter_numbers(spec, total):
    numbers = set()
    if not spec and total == 1:
        return [1]
    for part in (spec or "").split(","):
        if not re.fullmatch(r"[1-9]\d{0,5}(?:-[1-9]\d{0,5})?", part):
            raise ValueError("请用 --episodes 指定网络版章节，如 1-3,5")
        ends = list(map(int, part.split("-")))
        if not 1 <= ends[0] <= ends[-1] <= total or ends[-1] - ends[0] >= 50:
            raise ValueError("章节超出范围或一次超过 50 章")
        numbers.update(range(ends[0], ends[-1] + 1))
    if not 1 <= len(numbers) <= 50:
        raise ValueError("一次选择 1 至 50 章")
    return sorted(numbers)


def epub(path, title, author, chapters):
    def xml(text):
        return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text))

    def html(heading, body):
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="ja">'
            "<head><title>" + xml(heading) + "</title></head><body>" + body + "</body></html>"
        )

    with ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr(
            "META-INF/container.xml",
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        items = spine = nav = ""
        for i, (heading, text, url) in enumerate(chapters, 1):
            items += f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>'
            spine += f'<itemref idref="c{i}"/>'
            nav += f'<li><a href="c{i}.xhtml">{xml(heading)}</a></li>'
            body = (
                "<h1>"
                + xml(heading)
                + "</h1>"
                + "".join("<p>" + xml(line) + "</p>" for line in text.splitlines())
            )
            z.writestr(
                f"c{i}.xhtml",
                html(heading, body + f'<p><a href="{xml(url)}">原文</a></p>'),
                ZIP_DEFLATED,
            )
        z.writestr(
            "nav.xhtml", html(title, '<nav epub:type="toc"><h1>目次</h1><ol>' + nav + "</ol></nav>")
        )
        modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        z.writestr(
            "book.opf",
            f"""<package version="3.0" unique-identifier="uid" xmlns="http://www.idpf.org/2007/opf">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">urn:uuid:{uuid4()}</dc:identifier>
<dc:title>{xml(title)}</dc:title><dc:creator>{xml(author)}</dc:creator><dc:language>ja</dc:language>
<meta property="dcterms:modified">{modified}</meta></metadata>
<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>{items}</manifest>
<spine>{spine}</spine></package>""",
        )


def novel(a):
    code = a.ncode.lower()
    if not re.fullmatch(r"n\d{4}[a-z]{1,2}", code):
        raise ValueError("需要有效 Ncode")
    rows = s.narou(ncode=code)
    if len(rows) != 1 or rows[0]["ncode"] != code:
        raise ValueError("未找到对应小说")
    book = rows[0]
    if not a.save and not a.episodes and book["episodes"] > 1:
        return dict(status="choose_episodes", book=book)
    nums = chapter_numbers(a.episodes, book["episodes"])
    edition = book["title"][:70] + " [Web " + (a.episodes or "1") + "]"
    out = target(a, edition + "." + a.format)
    if out and out.suffix.lower() != "." + a.format:
        raise ValueError("文件扩展名与所选格式不一致")
    if not a.save:
        return dict(
            status="preview",
            book=book,
            episodes=nums,
            format=a.format,
            scope="仅网络版正文，不含插图及注音",
        )
    with tx.staging(out, code + str(nums) + str(book.get("updated"))) as folder:
        chapters = []
        for n in nums:
            url = book["url"] + ("" if book["short"] else f"{n}/")

            def fetch(path):
                with tx.open_url(url) as r:
                    if r.url.rstrip("/") != url.rstrip("/") or r.status != 200:
                        raise ValueError("章节跳转或不可读，未保存")
                    raw = r.read(4000001)
                if len(raw) > 4000000:
                    raise ValueError("章节过大")
                parser = Body()
                parser.feed(raw.decode("utf8"))
                text = "".join(parser.parts).strip()
                if not text or parser.depth:
                    raise ValueError("未找到完整公开正文，可能需要登录或版式变化")
                title = "".join(parser.heading).strip()
                path.write_text(
                    json.dumps([f"第{n}話 " + title, text, url], ensure_ascii=False), "utf8"
                )
                if n != nums[-1]:
                    time.sleep(1.5)

            part = tx.checkpoint(folder, n, fetch)
            chapters.append(json.loads(part.read_text("utf8")))
        if a.format == "epub":
            epub(folder / "ready", edition, book["author"], chapters)
        else:
            (folder / "ready").write_text(
                edition + "\n" + book["author"] + "\n\n" + "\n\n".join("\n".join(c) for c in chapters),
                "utf8",
            )
        return dict(tx.publish(folder, out), book=book, episodes=nums, scope="网络版正文")


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="cmd", required=True)
    dmhy.options(cmds)
    p = cmds.add_parser("search", help="定位指定漫画或轻小说")
    p.add_argument("kind", choices=("manga", "novel"))
    p.add_argument("title")
    p.add_argument("--original")
    p.add_argument("--author")
    p.add_argument("--volume")
    p.add_argument("--lang", choices=s.LANG, default="zh")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--no-google", action="store_true")
    p.add_argument("--files", action="store_true")
    extra = p.add_mutually_exclusive_group()
    extra.add_argument("--dmhy", dest="dmhy", action="store_true", default=None, help="同时查动漫花园")
    extra.add_argument("--no-dmhy", dest="dmhy", action="store_false", help="不查动漫花园")
    cmds.add_parser("links", help="解析公开下载页").add_argument("url")
    p = cmds.add_parser("volume", help="预览指定卷的收录话数，确认清单后逐话下载")
    p.add_argument("series")
    p.add_argument("--lang", choices=s.LANG, required=True)
    p.add_argument("--volume", required=True)
    p.add_argument("--plan")
    p.add_argument("--dest")
    p.add_argument("--authorized", action="store_true")
    p.add_argument("--save", action="store_true")
    for name in ("chapters", "manga", "novel", "file"):
        p = cmds.add_parser(name)
        if name in ("chapters", "manga"):
            if name == "chapters":
                p.add_argument("series")
                p.add_argument("--limit", type=int, default=30)
                p.add_argument("--offset", type=int, default=0)
            else:
                p.add_argument("chapter_id")
                p.add_argument("--series")
            p.add_argument("--volume")
            p.add_argument("--chapter")
            p.add_argument("--lang", choices=s.LANG, required=True)
        if name == "novel":
            p.add_argument("ncode")
            p.add_argument("--episodes")
            p.add_argument("--format", choices=("txt", "epub"), default="epub")
        if name == "file":
            p.add_argument("url")
            p.add_argument("--sha256")
            p.add_argument("--workers", type=int, choices=range(1, 5), default=3)
        if name != "chapters":
            p.add_argument("--name")
            p.add_argument("--dest")
            p.add_argument("--save", action="store_true")
            p.add_argument("--authorized", action="store_true", help="已核实允许下载")
    a = parser.parse_args()
    if (
        not 1 <= getattr(a, "limit", 1) <= (10 if a.cmd == "search" else 100)
        or getattr(a, "offset", 0) < 0
    ):
        parser.error("搜索返回 1–10 条，章节返回 1–100 条，offset 非负")
    return a


def entry():
    sys.stdout.reconfigure(encoding="utf8")
    args = options()
    try:
        if getattr(args, "save", False) and (not args.dest or not args.authorized):
            raise ValueError("写入需指定现有绝对目录 --dest，并核实下载许可后加 --authorized")
        result = dict(
            dmhy=dmhy.run,
            search=s.search,
            volume=volume,
            links=lambda a: s.inspect(a.url),
            file=file,
            chapters=s.chapters,
            manga=manga,
            novel=novel,
        )[args.cmd](args)
    except tx.ERRORS + (LookupError, RuntimeError) as exc:
        result = s.error(exc)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(
        1
        if result.get("status")
        in (
            "error",
            "paused",
            "partial",
            "external_or_unavailable",
            "rate_limited",
            "temporarily_unavailable",
        )
        else 0
    )


if __name__ == "__main__":
    entry()
