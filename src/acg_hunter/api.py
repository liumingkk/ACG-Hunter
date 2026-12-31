"""Shared service functions. Public catalogue calls never request personal account access."""

from dataclasses import asdict, dataclass
from types import SimpleNamespace
from urllib.parse import urldefrag, urlsplit

from .normalization.characters import resolve
from .providers import wiki
from .providers.bangumi import bangumi
from .research.lookup import lookup


@dataclass(frozen=True)
class Candidate:
    source: str
    title: str
    url: str
    id: str | None
    summary: str


def candidates(data):
    seen = set()
    for source in ("official", "bangumi", "moegirl", "wikipedia", "baidu_baike", "google"):
        group = data.get(source, {})
        for row in group.get("items") or group.get("results") or []:
            url = row.get("permalink") or row.get("url") or ""
            try:
                parts = urlsplit(url)
                if parts.scheme not in ("https", "http") or not parts.hostname or parts.username:
                    continue
            except ValueError:
                continue
            key = urldefrag(url)[0]
            if key in seen:
                continue
            seen.add(key)
            title = row.get("title") or row.get("name_cn") or row.get("name") or row.get("lemmaTitle")
            ident = row.get("id") or row.get("page_id")
            desc = (
                row.get("summary")
                or row.get("snippet")
                or row.get("description")
                or row.get("text")
                or ""
            )
            yield Candidate(
                source, str(title or url), url, str(ident) if ident else None, str(desc)[:350]
            )


def search(
    keyword,
    kind="subject",
    lang="zh",
    work="",
    limit=5,
    stage="auto",
    subject_id=None,
    official_term=None,
    zh_term=None,
    wiki_term=None,
    zh_work=None,
    alias=(),
    media_type=None,
    fail_fast=False,
):
    if type(fail_fast) is not bool:
        raise ValueError("fail_fast must be boolean")
    keyword = keyword.strip()
    if (
        not 1 <= len(keyword) <= 160
        or not 1 <= limit <= 10
        or kind not in bangumi.KINDS
        or lang not in wiki.LANGS
    ):
        raise ValueError("Invalid query, kind, language or limit")
    if stage not in ("auto", "primary", "secondary", "official", "other"):
        raise ValueError("Unknown stage")
    if media_type and (media_type not in bangumi.TYPES or kind != "subject"):
        raise ValueError("Invalid media type")
    role = kind in ("character", "game-character")
    if subject_id is not None and (not role or subject_id < 1):
        raise ValueError("Provide a character and valid work ID")
    if len(work) > 160 or any(
        s is not None and not s.strip() for s in [official_term, zh_term, wiki_term, zh_work, *alias]
    ):
        raise ValueError("Invalid context or aliases")
    matches = resolve(keyword) if role else []
    names = list(alias)
    if len(matches) == 1 and not subject_id:
        names += matches[0]["names"]
    args = SimpleNamespace(
        cmd="search",
        keyword=keyword,
        stage=stage,
        kind=kind,
        context=work,
        lang=lang,
        limit=limit,
        offset=0,
        subject_id=subject_id,
        official_term=official_term,
        zh_term=zh_term,
        wiki_term=wiki_term,
        zh_work=zh_work,
        alias=list(dict.fromkeys(names)),
        type=media_type,
        fail_fast=fail_fast,
    )
    data = lookup(args)
    items = [asdict(row) for row in candidates(data)]
    sources = {
        k: v.get("status", "unknown") for k, v in data.items() if isinstance(v, dict) and "status" in v
    }
    errors = [
        k
        for k, v in sources.items()
        if v not in ("ok", "candidates", "empty", "unconfirmed", "news_only")
    ]
    status = ("partial" if errors else "results") if items else ("error" if errors else "empty")
    if data.get("stopped_at"):
        status = "partial" if items else ("error" if errors else "empty")
    return dict(
        status=status,
        query=keyword,
        kind=kind,
        sources=sources,
        retry_after_seconds={
            k: data[k]["retry_after_seconds"] for k in sources if "retry_after_seconds" in data[k]
        },
        items=items,
        identity=data.get("identity"),
        **(
            {"warning": data["wikipedia"]["warning"]}
            if data.get("wikipedia", {}).get("warning")
            else {}
        ),
        next=data["next"],
        **({"stopped_at": data["stopped_at"]} if "stopped_at" in data else {}),
        checked_at=data["checked_at"],
    )


def pixiv_search(keyword, kind="illust", limit=5, no_ai=False):
    from .providers.pixiv import pixiv_client, works

    if type(no_ai) is not bool:
        raise ValueError("no_ai must be a boolean")
    if kind not in works.TYPES or not 1 <= limit <= 20:
        raise ValueError("Invalid type or limit")
    return works.search(
        pixiv_client.Client(),
        SimpleNamespace(
            query=keyword,
            kind=kind,
            limit=limit,
            no_ai=no_ai,
            match="tag",
            page=1,
            language=None,
            tag=[],
            author=None,
        ),
    )


def watching(limit=10):
    if not 1 <= limit <= 50:
        raise ValueError("Invalid limit")
    return bangumi.collections(
        SimpleNamespace(mine=True, username=None, limit=limit, offset=0, state="doing", type="anime")
    )
