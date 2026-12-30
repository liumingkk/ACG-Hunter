"""DMHY public catalogue. Preview is HTTP-only. P2P always needs explicit opt-in."""

import base64
import html
import json
import os
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from acg_hunter import USER_AGENT
from acg_hunter.core.config import data_dir
from acg_hunter.core.rate_limit import guard

BASE = "https://share.dmhy.org"
KINDS = {"manga": 3, "novel": 0, "anime": 2, "season": 31, "all": 0}
CATEGORIES = {"manga": {3, 41, 42}, "anime": {2, 31}, "season": {31}, "novel": {1, 3, 41, 42}}
BOOK_RX = r"轻小说|輕小說|小说|小說|小説|ライトノベル|light[ -]?novel"
FORMAT_RX = r"(?<![A-Z])(EPUB|TXT|MOBI|AZW3|PDF|CBZ)(?![A-Z])"
HASH = re.compile(r"[a-f0-9]{40}")
RUNTIME = "libtorrent-2.1.3-cp312"


def site_url(url):
    p = urlsplit(urljoin(BASE + "/", url))
    if (
        p.scheme != "https"
        or p.netloc != "share.dmhy.org"
        or not p.path.startswith("/topics/")
        or "\\" in url
        or any(ord(c) < 32 for c in url)
    ):
        raise ValueError("仅接受 share.dmhy.org 的 HTTPS 资源页")
    return quote(p._replace(fragment="").geturl(), safe="/:;?&=%,+@!$()*'-._~")


class SiteRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, site_url(newurl))


def fetch(url):
    request = Request(
        site_url(url),
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "identity",
        },
    )
    with guard(BASE), build_opener(SiteRedirect).open(request, timeout=16) as r:
        if r.status != 200 or r.headers.get_content_type() != "text/html":
            raise ValueError("动漫花园未返回正常页面")
        raw = r.read(4000001)
    if not raw or len(raw) > 4000000:
        raise ValueError("响应为空或过大")
    return raw.decode("utf-8-sig")


def infohash(magnet):
    p = urlsplit(magnet)
    if p.scheme != "magnet":
        raise ValueError("没有可验证的磁力链接")
    for xt in parse_qs(p.query).get("xt", []):
        kind, _, value = xt.lower().rpartition(":")
        if kind != "urn:btih":
            continue
        if HASH.fullmatch(value):
            return value
        if re.fullmatch("[a-z2-7]{32}", value):
            return base64.b32decode(value.upper()).hex()
    raise ValueError("无法识别 BTIH")


def text(raw):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", "", raw)).split())


def detail_url(url):
    url = site_url(url)
    p = urlsplit(url)
    if not re.fullmatch(r"/topics/view/[1-9]\d*_[^/]+\.html", p.path) or p.query:
        raise ValueError("请使用搜索结果中的完整详情链接，不能只填编号")
    return url


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.table = False
        self.cells = None
        self.rows = []
        self.current = None
        self.active = None
        self.primary = ""
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        href = a.get("href") or ""
        if tag == "title":
            self.in_title = True
        if tag == "a" and a.get("id") == "a_magnet" and not self.primary:
            self.primary = href
        if tag == "table" and a.get("id") == "topic_list":
            self.table = True
        if not self.table:
            return
        if tag == "tr":
            self.cells = []
            self.row = {"title": "", "hash": "", "url": "", "category_id": 0}
        if self.cells is None:
            return
        if tag == "td":
            self.cells.append([])
            self.current = self.cells[-1]
        if tag == "a":
            if len(self.cells) == 2:
                m = re.fullmatch(r"/topics/list/sort_id/([0-9]+)", href)
                if m:
                    self.row["category_id"] = int(m[1])
            if len(self.cells) == 3 and "/topics/view/" in href and not self.row["url"]:
                try:
                    self.row["url"] = detail_url(href)
                except ValueError:
                    return
                self.active = "title"
            if len(self.cells) == 4 and href.startswith("magnet:") and not self.row["hash"]:
                try:
                    self.row["hash"] = infohash(href)
                except ValueError:
                    pass

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.current is not None:
            self.current.append(data)
        if self.active == "title":
            self.row["title"] += data

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == "a":
            self.active = None
        if tag == "td":
            self.current = None
        if tag == "table":
            self.table = False
        if tag == "tr" and self.cells is not None:
            if len(self.cells) >= 9 and self.row["url"] and self.row["title"].strip():
                c = [" ".join("".join(t).split()) for t in self.cells]

                def number(i):
                    v = c[i].replace(",", "")
                    return int(v) if re.fullmatch(r"[0-9]{1,10}", v) else None

                date = re.search(r"\d{4}/\d+/\d+\s+\d+:\d+", c[0])
                self.row.update(
                    title=" ".join(self.row["title"].split()),
                    category=c[1],
                    size=c[4],
                    seeds=number(5),
                    peers=number(6),
                    completed=number(7),
                    publisher=c[8],
                    published=date[0] if date else c[0],
                )
                self.rows.append(self.row)
            self.cells = None
            self.current = None
            self.active = None


def parse(raw):
    p = Page()
    p.feed(raw)
    p.close()
    if "動漫花園" not in p.title and "动漫花园" not in p.title:
        raise ValueError("无法确认来源，可能需要站内验证")
    return p


def search(keyword, kind="all", limit=10, page=1, min_seeds=0, contains=None):
    keyword = keyword.strip()
    if not 1 <= len(keyword) <= 50 or not 1 <= limit <= 80 or not 1 <= page <= 999 or min_seeds < 0:
        raise ValueError("关键词限 1–50 字，页码 1–999，数量 1–80，种子数不得为负")
    q = {"keyword": keyword}
    if KINDS[kind]:
        q["sort_id"] = KINDS[kind]
    base = "/topics/list" + (f"/page/{page}" if page > 1 else "")
    url = BASE + base + "?" + urlencode(q)
    raw = fetch(url)
    parsed = parse(raw)
    if not parsed.rows and not re.search("沒有可顯示資源|没有可显示资源", raw):
        raise ValueError("未识别资源列表，不能判定为零命中")
    selected = []
    seen = set()
    for row in parsed.rows:
        if kind in CATEGORIES and row["category_id"] not in CATEGORIES[kind]:
            continue
        if row["category_id"] in (4, 15, 43, 44):
            continue
        if min_seeds and (row["seeds"] or 0) < min_seeds:
            continue
        if contains and contains.casefold() not in row["title"].casefold():
            continue
        marker = row["hash"] or row["url"]
        if marker in seen:
            continue
        seen.add(marker)
        if kind == "novel":
            row["format_hints"] = sorted(set(re.findall(FORMAT_RX, row["title"].upper())))
            row["novel_hint"] = bool(re.search(BOOK_RX, row["title"], re.I))
        selected.append(row)
    if kind == "novel":
        selected.sort(key=lambda r: (not r["novel_hint"], not r["format_hints"]))
    return dict(
        status="candidates" if selected else "empty",
        query=keyword,
        url=url,
        kind=kind,
        page=page,
        next_page=page + 1 if f"/topics/list/page/{page + 1}?" in raw else None,
        matched_on_page=len(selected),
        items=selected[:limit],
        note="本页标题候选，需核对版本、文件和授权。种子数是站点快照。",
    )


def detail(url):
    url = detail_url(url)
    raw = fetch(url)
    doc = parse(raw)
    key = infohash(doc.primary)
    meta = re.search(r"<h3[^>]*>(.*?)</h3>(.*?)</ul>", raw, re.S | re.I)
    if not meta:
        raise ValueError("未识别详情，停止操作")
    summary = text(meta[2])

    def field(pattern):
        match = re.search(pattern, summary)
        return match[1] if match else None

    block = re.search(r'<div class="file_list"[^>]*>(.*?)</div>', raw, re.S)
    files = []
    if block:
        for entry in re.findall(r"<li[^>]*>(.*?)</li>", block[1], re.S):
            label = text(re.sub(r'<span class="bt_file_size">.*?</span>', "", entry, flags=re.S))
            files.append(label or None)
    return dict(
        status="preview",
        title=text(meta[1]),
        url=url,
        hash=key,
        category=field(r"所屬分類:\s*(\S+)"),
        size=field(r"文件大小:\s*(\S+)"),
        file_count=len(files) or None,
        filenames=[n for n in files if n][:40],
        note="仅预览网页，未连接 BT 网络。实际文件以种子元数据为准。",
    )


def worker(payload):
    if os.name != "nt":
        raise ValueError("BT engine requires Windows x64")
    root = Path(os.environ.get("APPDATA", ".")) / "uv/python"
    runtimes = sorted(root.glob("cpython-3.12.*-windows-x86_64-none/python.exe"), reverse=True)
    runtime = data_dir() / "runtime" / RUNTIME
    if not runtime.is_dir():
        raise ValueError("本机缺少专用 BT 引擎，请参照 DMHY 说明安装")
    executable = [str(runtimes[0])] if runtimes else ["py", "-3.12"]
    cmd = executable + [
        "-I",
        "-B",
        "-X",
        "utf8",
        str(Path(__file__).with_name("bt_worker.py.worker")),
        str(runtime),
    ]
    env = {
        n: v
        for n, v in os.environ.items()
        if n.upper()
        in (
            "LOCALAPPDATA",
            "TEMP",
            "TMP",
            "SYSTEMROOT",
            "USERPROFILE",
            "PATH",
            "WINDIR",
            "APPDATA",
            "SYSTEMDRIVE",
        )
    }
    try:
        result = subprocess.run(
            cmd,
            input=json.dumps(payload),
            capture_output=True,
            encoding="utf8",
            env=env,
            timeout=payload.get("timeout", 0) + 45,
        )
    except subprocess.TimeoutExpired:
        if payload["action"] == "engine":
            raise ValueError("检查 BT 引擎超时")
        raise
    if not result.stdout.strip():
        raise ValueError("BT 引擎未能运行，请检查 Python 3.12 和专用 libtorrent")
    return json.loads(result.stdout)


def run(a):
    if a.action == "engine":
        return worker({"action": "engine"})
    if a.action == "search":
        return search(a.keyword, a.kind, a.limit, a.page, a.min_seeds, a.contains)
    if a.action != "show" and not a.authorized:
        raise ValueError("未确认资源授权")
    if a.action == "fetch" and not a.p2p:
        raise ValueError("未确认 P2P 授权")
    info = detail(a.url)
    if a.action == "show":
        return info
    if info["category"] not in (
        "動畫",
        "季度全集",
        "漫畫",
        "港台原版",
        "日文原版",
        "其他",
        "ＲＡＷ",
        "动画",
        "漫画",
    ):
        raise ValueError("下载仅支持动画、漫画及书籍相关分类")
    if not a.hash or a.hash.lower() != info["hash"]:
        raise ValueError("请核实授权，传入 --authorized 和与本次预览一致的 --hash")
    if a.action == "magnet":
        return dict(info, status="magnet_only", magnet="magnet:?xt=urn:btih:" + info["hash"])
    folder = Path(a.dest)
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError("请使用已存在的绝对目录")
    if not 30 <= a.timeout <= 86400 or not 1 <= a.max_gib <= 64:
        raise ValueError("超时范围 30–86400 秒，大小上限 1–64 GiB")
    job = dict(
        action="download" if a.save else "metadata",
        dest=str(folder.resolve()),
        authorized=a.authorized,
        p2p=a.p2p,
        hash=info["hash"],
        timeout=a.timeout,
        max_gib=a.max_gib,
    )
    try:
        outcome = worker(job)
    except subprocess.TimeoutExpired:
        outcome = {"status": "paused", "reason": "引擎超时，重新执行将校验已下载部分"}
    return dict(outcome, source=info["url"], title=info["title"], hash=info["hash"])


def options(cmds):
    root = cmds.add_parser("dmhy", help="动漫花园公开检索、详情和授权 BT 下载")
    actions = root.add_subparsers(dest="action", required=True)
    actions.add_parser("engine", help="检查独立 BT 引擎，不联网")
    p = actions.add_parser("search", help="按分类和关键词查找")
    p.add_argument("keyword")
    p.add_argument("--kind", choices=KINDS, default="all")
    p.add_argument("--min-seeds", type=int, default=0)
    p.add_argument("--contains")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--page", type=int, default=1)
    for name in ("show", "magnet", "fetch"):
        p = actions.add_parser(name)
        p.add_argument("url")
        if name != "show":
            p.add_argument("--authorized", action="store_true")
            p.add_argument("--hash", required=True)
        if name == "fetch":
            p.add_argument("--dest", required=True)
            p.add_argument("--p2p", action="store_true")
            p.add_argument("--save", action="store_true")
            p.add_argument("--max-gib", type=int, default=2)
            p.add_argument("--timeout", type=int, default=300)
