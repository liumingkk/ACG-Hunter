"""Public Moegirl search and article reader. No browser or JavaScript."""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from acg_hunter import USER_AGENT
from acg_hunter.core.rate_limit import guard, http_error

BASE = "https://zh.moegirl.org.cn"


def onsite(url):
    return urlsplit(url).netloc == "zh.moegirl.org.cn" and urlsplit(url).scheme == "https"


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not onsite(newurl):
            raise ValueError("萌娘百科返回站外跳转，停止读取")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.title = ""
        self.in_title = False
        self.hidden = None
        self.parts = []
        self.links = {}
        self.results = {}
        self.canonical = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href", "")
        if tag == "div" and (self.depth or a.get("id") == "mw-content-text"):
            self.depth += 1
        if not self.depth:
            return
        if tag in ("style", "script", "noscript"):
            self.hidden = tag
        if tag in ("p", "li", "br", "tr", "h2", "h3", "div", "dt", "dd"):
            self.parts.append("\n")
        if tag in ("th", "td"):
            self.parts.append(" ")
        if tag == "a" and a.get("title") and a.get("href"):
            target = urljoin(BASE, a["href"])
            if onsite(target) and not urlsplit(target).query and not a["href"].startswith("#"):
                self.links.setdefault(a["title"], target)
                if "data-serp-pos" in a:
                    self.results.setdefault(a["title"], target)

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == self.hidden:
            self.hidden = None
        if tag == "div" and self.depth:
            self.depth -= 1
        if self.depth and tag in ("p", "li", "h2", "h3", "tr"):
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.depth and not self.hidden:
            self.parts.append(data)


def parse(html, url, term, limit, chars, find=""):
    doc = Article()
    doc.feed(html)
    doc.close()
    title = doc.title.split(" - 萌娘百科")[0].strip()
    lines = [
        re.sub(r"\s+", " ", line).strip() for line in "".join(doc.parts).splitlines() if line.strip()
    ]
    if "萌娘百科" not in doc.title or not lines:
        raise ValueError("页面未提供可核验的萌娘百科正文，可能需要验证或版式变化")
    result = {"query": term, "url": url, "items": []}
    if "mw-special-Search" in html or title == "搜索结果":
        result["scope"] = "search"
        if any("找不到和查询相匹配的结果" in line for line in lines):
            return result
        links = list(doc.results.items())
        if not links:
            raise ValueError("搜索页未解析到有效链接")
        result["items"] = [{"title": t, "url": u} for t, u in links[:limit]]
        return result
    if not title or title in ("首页", "登录", "人机验证"):
        raise ValueError("未取得目标词条")
    if doc.canonical and onsite(doc.canonical):
        result["url"] = doc.canonical
    disambig = "mw-disambig" in html or "可以指" in "\n".join(lines)[:500] or "消歧义" in title
    if find:
        idx = [i for i, line in enumerate(lines) if find.casefold() in line.casefold()]
        result["matched_lines"] = len(idx)
        keep = {j for i in idx for j in range(i - 1, i + 2)}
        lines = [line for j, line in enumerate(lines) if j in keep]
    body = "\n".join(lines)
    entry = {"title": title, "url": result["url"], "text": body[:chars], "truncated": len(body) > chars}
    revision = re.search(r'"wgRevisionId":(\d+)', html)
    if revision:
        entry["revision"] = int(revision[1])
    if disambig:
        entry["links"] = [{"title": t, "url": u} for t, u in list(doc.links.items())[:limit]]
    result.update(scope="disambiguation" if disambig else "article", items=[entry])
    return result


def search(term, limit=5, chars=1100, find="", direct=False):
    term = term.strip()
    if term in ("", ".", ".."):
        raise ValueError("请提供检索词")
    path = "/" + quote(term, safe="") if direct else "/index.php?" + urlencode({"search": term})
    req = Request(BASE + path, headers={"User-Agent": USER_AGENT})
    with guard(BASE), build_opener(LocalOnly).open(req, timeout=12) as r:
        if r.headers.get_content_type() != "text/html":
            raise ValueError("响应并非网页")
        html = r.read(8000001)
        if len(html) > 8000000:
            raise ValueError("页面过大，请缩小查询范围")
        return parse(html.decode("utf8", "replace"), r.url, term, limit, chars, find)


def entry():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("term")
    p.add_argument("--direct", action="store_true")
    p.add_argument("--find", default="")
    p.add_argument("--chars", type=int, default=1800)
    a = p.parse_args()
    try:
        data = search(a.term, chars=max(1, min(a.chars, 12000)), find=a.find, direct=a.direct)
        data.update(
            status="candidates" if data["items"] else "empty",
            checked_at=datetime.now(timezone.utc).isoformat(),
        )
    except HTTPError as e:
        data = http_error(e)
    except (ValueError, OSError, HTTPException) as e:
        data = {"status": "error", "reason": str(e)}
    print(json.dumps(data, ensure_ascii=False, indent=2))
    sys.exit(int(data["status"] == "error" or "http" in data))


if __name__ == "__main__":
    entry()
