"""Google official-site discovery and supplemental search. HTTP only, no page execution."""

import argparse
import json
import os
import sys
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from xml.etree import ElementTree

from acg_hunter import USER_AGENT
from acg_hunter.core.rate_limit import guard, http_error

UA = USER_AGENT
LOCALES = {
    "zh": ("zh-CN", "CN", "CN:zh-Hans"),
    "ja": ("ja", "JP", "JP:ja"),
    "en": ("en-US", "US", "US:en"),
    "fr": ("fr", "FR", "FR:fr"),
}


def fetch(url):
    with guard(url), urlopen(Request(url, headers={"User-Agent": UA}), timeout=12) as r:
        if urlsplit(r.url).hostname not in (
            "www.google.com",
            "news.google.com",
            "www.googleapis.com",
            "consent.google.com",
        ):
            raise ValueError("unexpected_redirect")
        return r.read(4000000).decode(r.headers.get_content_charset() or "utf-8", "replace")


class WebResults(HTMLParser):
    def __init__(self):
        super().__init__()
        self.href = ""
        self.heading = None
        self.results = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href") or ""
        if tag == "h3" and self.href:
            self.heading = []

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)

    def handle_endtag(self, tag):
        if tag == "h3" and self.heading is not None:
            url = self.href
            if url.startswith("/url?"):
                params = parse_qs(urlsplit(url).query)
                url = (params.get("q") or params.get("url") or [""])[0]
            title = "".join(self.heading).strip()
            self.heading = None
            parsed = urlsplit(url)
            if title and parsed.scheme in ("http", "https") and parsed.hostname:
                self.results.append({"title": title, "url": url})
        if tag == "a":
            self.href = ""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def organic(query, lang, limit, key):
    # Only enabled with the plugin-specific opt-in key. Never forward it on redirects.
    payload = json.dumps({"q": query, "hl": LOCALES[lang][0], "num": 10}).encode()
    req = Request(
        "https://google.serper.dev/search",
        data=payload,
        headers={"X-API-KEY": key, "Content-Type": "application/json"},
    )
    with guard(req.full_url), build_opener(NoRedirect).open(req, timeout=15) as response:
        data = json.load(response)
    if not isinstance(data.get("organic"), list):
        raise ValueError("invalid_response")
    rows = []
    for entry in data["organic"]:
        link = entry.get("link") or ""
        if link.startswith(("https://", "http://")) and entry.get("title"):
            rows.append(dict(title=entry["title"], url=link, snippet=entry.get("snippet")))
    return rows[:limit]


def google(query, lang="zh", limit=5, *, allow_news=True):
    hl, country, edition = LOCALES[lang]
    url = "https://www.google.com/search?" + urlencode({"q": query, "hl": hl})
    result = {"query": query, "google_url": url}
    key, cx = os.getenv("GOOGLE_CSE_API_KEY"), os.getenv("GOOGLE_CSE_ID")
    try:
        from acg_hunter.core.credentials import read

        provider = read("Serper")
        if provider:
            items = organic(query, lang, limit, provider)
            return dict(result, source="Google Search via Serper", status="ok", items=items)
        if key and cx:
            params = urlencode({"q": query, "key": key, "cx": cx, "hl": hl, "num": min(limit, 10)})
            data = json.loads(fetch("https://www.googleapis.com/customsearch/v1?" + params))
            if "error" in data or "searchInformation" not in data:
                raise ValueError("unexpected_json")
            return dict(
                result,
                source="Google Custom Search",
                status="ok",
                items=[
                    {"title": r["title"], "url": r["link"], "snippet": r.get("snippet")}
                    for r in data.get("items", [])
                ],
            )
        html = fetch(url)
        if "consent.google.com/save" in html or "g-recaptcha" in html or "unusual traffic" in html:
            return dict(result, status="verification_required", items=[])
        parser = WebResults()
        parser.feed(html)
        if parser.results:
            return dict(result, source="Google Search", status="ok", items=parser.results[:limit])
        result["web_status"] = "javascript_required" if "enablejs" in html else "no_readable_results"
        if not allow_news:
            return dict(result, status=result["web_status"], items=[])
        # News is a separate, narrower Google source. Never label it a web result.
        feed = "https://news.google.com/rss/search?" + urlencode(
            {"q": query, "hl": hl, "gl": country, "ceid": edition}
        )
        root = ElementTree.fromstring(fetch(feed))
        if root.find("channel") is None:
            raise ValueError("unexpected_feed")
        rows = [
            {
                "title": x.findtext("title"),
                "url": x.findtext("link"),
                "publisher": x.findtext("source"),
                "date": x.findtext("pubDate"),
            }
            for x in root.findall("./channel/item")[:limit]
        ]
        return dict(result, source="Google News RSS", status="news_only", items=rows)
    except HTTPError as e:
        details = http_error(e)
        if details["status"] == "error":
            details["status"] = "http_error"
        return dict(result, **details, code=e.code, items=[])
    except (
        OSError,
        HTTPException,
        ValueError,
        ElementTree.ParseError,
        KeyError,
        TypeError,
        LookupError,
    ):
        return dict(result, status="unavailable", items=[])


def entry():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("query")
    p.add_argument("--lang", choices=LOCALES, default="zh")
    a = p.parse_args()
    if not a.query.strip():
        p.error("需要查询关键词")
    data = google(a.query, a.lang)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    sys.exit(0 if data["status"] in ("ok", "news_only") else 1)


if __name__ == "__main__":
    entry()
