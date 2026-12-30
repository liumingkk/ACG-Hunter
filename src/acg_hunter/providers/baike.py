"""Read the public Baidu Baike lemma card for one term."""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from http.client import HTTPException
from unicodedata import normalize
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from acg_hunter import USER_AGENT
from acg_hunter.core.rate_limit import guard, http_error

API = "https://baike.baidu.com/api/openapi/BaikeLemmaCardApi"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def parse(data, term, find=""):
    result = dict(query=term, scope="card", items=[])
    if data == {}:
        return result
    if not isinstance(data, dict) or not data.get("title") or not data.get("url"):
        raise ValueError("未取得有效的百度百科词条卡片")
    link = urlsplit(data["url"])
    if link.scheme not in ("http", "https") or link.netloc != "baike.baidu.com":
        raise ValueError("词条地址异常")
    fields = []
    for row in data.get("card") or []:
        value = row.get("value")
        if row.get("name") and value:
            fields.append(
                {"name": row["name"], "values": value if isinstance(value, list) else [value]}
            )
    summary = data.get("abstract") or ""
    desc = data.get("desc") or ""
    if not (summary or desc or fields):
        raise ValueError("词条卡片缺少可核实内容")
    if find:
        key = find.casefold()
        fields = [row for row in fields if key in (row["name"] + str(row["values"])).casefold()]
        result["matched_fields"] = len(fields)
        result["matched_summary"] = key in (desc + " " + summary).casefold()
    result["items"].append(
        dict(
            title=data["title"],
            description=desc,
            summary=summary,
            url=link._replace(scheme="https", query="", fragment="").geturl(),
            lemma_id=data.get("newLemmaId"),
            has_other_senses=str(data.get("hasOther")) == "1",
            fields=fields,
        )
    )
    return result


def search(term, find=""):
    term = term.strip()
    if not term:
        raise ValueError("请提供中文词条名")
    params = urlencode(dict(scope=103, format="json", appid=379020, bk_key=term))
    req = Request(
        API + "?" + params,
        headers={"User-Agent": USER_AGENT},
    )
    with guard(API), build_opener(NoRedirect).open(req, timeout=12) as r:
        raw = r.read(2000001)
        if len(raw) > 2000000:
            raise ValueError("响应异常大")
        return parse(json.loads(raw), term, find)


def compact(text):
    return "".join(ch for ch in normalize("NFKC", text).casefold() if ch.isalnum())


def search_role(term, work, aliases=(), find=""):
    target = compact(work)
    if not target:
        raise ValueError("需要有效作品名")
    terms = [term] + [a for a in aliases if re.search(r"[\u3400-\u9fff]", a)]
    log = []
    for name in list(dict.fromkeys(terms))[:3]:
        data = search(name, find)
        if not data["items"]:
            log.append(dict(query=name, status="empty"))
            continue
        card = data["items"][0]
        if target in compact(card["description"] + " " + card["summary"]):
            log.append(dict(query=name, status="work_mentioned"))
            return dict(data, work=work, attempts=log)
        log.append(
            dict(
                query=name,
                status="work_unconfirmed",
                title=card["title"],
                description=card["description"],
                url=card["url"],
            )
        )
    result = dict(query=term, scope="card", work=work, attempts=log, items=[])
    if any(x["status"] == "work_unconfirmed" for x in log):
        result["status"] = "unconfirmed"
    return result


def entry():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("term")
    p.add_argument("--find", default="")
    p.add_argument("--work", help="角色所属作品中文名，筛除摘要中未核实作品的卡片")
    p.add_argument("--alias", action="append", default=[], help="经核实的角色译名，可重复")
    a = p.parse_args()
    try:
        data = search_role(a.term, a.work, a.alias, a.find) if a.work else search(a.term, a.find)
        data.setdefault("status", "candidates" if data["items"] else "empty")
        data.update(checked_at=datetime.now(timezone.utc).isoformat())
    except HTTPError as e:
        data = http_error(e)
    except (ValueError, OSError, HTTPException, AttributeError, TypeError) as e:
        data = {"status": "error", "reason": str(e)}
    print(json.dumps(data, ensure_ascii=False, indent=2))
    sys.exit(int(data["status"] == "error" or "http" in data))


if __name__ == "__main__":
    entry()
