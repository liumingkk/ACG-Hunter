"""Opt-in, read-only acceptance checks against the providers in this checkout."""

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from acg_hunter import __version__  # noqa: E402
from acg_hunter.core import config, credentials  # noqa: E402
from acg_hunter.core.rate_limit import Limited  # noqa: E402

JP = "葬送のフリーレン"
ZH = "葬送的芙莉莲"
TITLES = (JP, ZH, "葬送的芙莉蓮", "Frieren")
OFFICIAL = JP + " 公式"
PUBLIC = {
    "bangumi": JP,
    "moegirl": ZH,
    "wiki-zh": ZH,
    "wiki-ja": "水瀬いのり",
    "baike": ZH,
    "google": OFFICIAL,
}
PIXIV = {
    f"pixiv-{kind}-{mode}": (kind, mode)
    for kind in ("illust", "manga", "novel")
    for mode in ("include", "exclude")
}
CHECKS = {
    **dict.fromkeys(PIXIV, JP),
    **PUBLIC,
    "manga": "Frieren",
    "novel": "転生したらスライムだった件",
    "dmhy": "葬送",
    "serper": OFFICIAL,
    "bangumi-account": "GET /v0/me",
    "pixiv-account": "GET / (verify identity)",
}
ACCESS = {"serper": "Serper", "bangumi-account": "Bangumi", "pixiv-account": "Pixiv"}


def environment(name):
    """Each worker inherits at most the one provider credential it needs."""
    env = os.environ.copy()
    service = ACCESS.get(name)
    for key in (*credentials.ENV.values(), "GOOGLE_CSE_API_KEY", "GOOGLE_CSE_ID"):
        if key != credentials.ENV.get(service):
            env.pop(key, None)
    if not service:
        env["ACGH_VAULT"] = "0"
    return env


def match(rows, hosts, titles, *, allow_home=False):
    if not isinstance(rows, list):
        return {"status": "invalid_response"}
    if not rows:
        return {"status": "empty", "count": 0}
    valid = 0
    for row in rows:
        if not isinstance(row, dict) or row.get("disambiguation"):
            continue
        try:
            link = urlsplit(row.get("url") or "")
            port = link.port
        except (ValueError, AttributeError):
            continue
        if (
            link.scheme != "https"
            or link.hostname not in hosts
            or link.username is not None
            or "\\" in link.netloc
        ):
            continue
        if port not in (None, 443) or (not allow_home and link.path in ("", "/")):
            continue
        names = [row.get(k) for k in ("title", "name", "name_cn")]
        names.extend((row.get("titles") or {}).values())
        if not any(isinstance(n, str) and n.strip() for n in names):
            continue
        valid += 1
        if any(t.casefold() in n.casefold() for n in names if isinstance(n, str) for t in titles):
            return {"status": "passed", "count": len(rows)}
    return {"status": "mismatch" if valid else "invalid_response", "count": len(rows)}


def query(name):
    from acg_hunter.providers import baike, moegirl, wiki
    from acg_hunter.providers.bangumi import bangumi

    term = CHECKS[name]
    secret = credentials.read(ACCESS[name]) if name in ACCESS else None
    if name in ACCESS and not secret:
        return {"status": "missing_credential"}
    if name == "bangumi-account":
        from acg_hunter.providers.bangumi import bangumi_auth

        me = bangumi.api("/v0/me", token=bangumi_auth.validate(secret))
        uid = me.get("id")
        return {"status": "passed" if type(uid) is int and uid > 0 else "invalid_response"}
    if name in PIXIV:
        from acg_hunter.providers.pixiv import pixiv

        kind, mode = PIXIV[name]
        opts = pixiv.parse(["search", kind, term, f"--{mode}-ai", "--limit", "48"])
        data = pixiv.search(pixiv.Client(), opts)
        rows = data["items"]
        if data["ai_filter"] != mode or any(
            row["kind"] != kind or type(row["ai_generated"]) is not bool for row in rows
        ):
            return {"status": "invalid_response"}
        flagged = sum(row["ai_generated"] for row in rows)
        if mode == "exclude" and flagged:
            return {"status": "mismatch", "count": len(rows), "ai_count": flagged}
        candidates = [
            {"url": row["url"], "title": " ".join([row["title"], *row["tags"]])} for row in rows
        ]
        return dict(match(candidates, {"www.pixiv.net"}, TITLES), ai_count=flagged)
    if name == "pixiv-account":
        from acg_hunter.providers.pixiv.pixiv_client import Client

        client = Client(secret).login()
        return {"status": "passed" if client.uid == secret.split("_", 1)[0] else "invalid_response"}
    if name == "bangumi":
        opts = SimpleNamespace(
            cmd="search", kind="subject", type="anime", keyword=term, limit=5, offset=0
        )
        rows = bangumi.search(opts)["items"]
        return match([r for r in rows if r.get("type") == 2], {"bgm.tv"}, TITLES)
    if name == "moegirl":
        data = moegirl.search(term, 5)
        if data.get("scope") == "disambiguation":
            return {"status": "mismatch"}
        return match(data["items"], {"zh.moegirl.org.cn"}, TITLES)
    if name.startswith("wiki-"):
        lang = name.split("-")[1]
        rows = wiki.search(lang, term, 5, "subject" if lang == "zh" else "seiyu")["results"]
        return match(rows, {f"{lang}.wikipedia.org"}, TITLES if lang == "zh" else (term,))
    if name == "baike":
        return match(baike.search(term)["items"], {"baike.baidu.com"}, TITLES)
    if name in ("google", "serper"):
        from acg_hunter.research import google_search

        if name == "serper":
            rows = google_search.organic(term, "ja", 10, secret)
        else:
            data = google_search.google(term, "ja", 10, allow_news=False)
            status = data["status"]
            if status in ("rate_limited", "temporarily_unavailable"):
                return {k: data[k] for k in ("status", "http", "retry_after_seconds", "cooldown")}
            if status == "http_error":
                return {"status": "http_error", "http": data["code"]}
            if status in (
                "verification_required",
                "no_readable_results",
                "javascript_required",
                "unavailable",
            ):
                return {"status": status}
            if status != "ok" or data.get("source") != "Google Search":
                return {"status": "invalid_response"}
            rows = data["items"]
        return match(rows, {"frieren-anime.jp", "www.frieren-anime.jp"}, TITLES, allow_home=True)
    from acg_hunter.downloaders import dmhy, sources

    if name == "manga":
        return match(sources.manga_search(term, 5), {"mangadex.org"}, TITLES)
    if name == "novel":
        return match(sources.narou(word=term, lim=5), {"ncode.syosetu.com"}, (term,))
    if name == "dmhy":
        return match(dmhy.search(term, limit=5)["items"], {"share.dmhy.org"}, (term,))
    raise ValueError("Unknown check")


def probe(name):
    # Provider exceptions and raw responses can include private data.
    try:
        cfg = config.settings()
    except (ValueError, OSError, TypeError):
        return {"status": "config_error"}
    try:
        config.configure_network(cfg)
        return query(name)
    except Limited as exc:
        return exc.details
    except HTTPError as exc:
        return {"status": "http_error", "http": exc.code}
    except TimeoutError:
        return {"status": "timeout"}
    except (URLError, OSError) as exc:
        return {
            "status": "timeout"
            if isinstance(getattr(exc, "reason", None), TimeoutError)
            else "network_error"
        }
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return {"status": "invalid_response"}
    except Exception:
        return {"status": "internal_error"}


def run_one(name, timeout):
    try:
        worker = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(Path(__file__).resolve()),
                "--live",
                "--worker",
                "--only",
                name,
            ],
            env=environment(name),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=True,
        )
        result = json.loads(worker.stdout)
        if not isinstance(result, dict) or result.get("status") not in (
            "passed",
            "empty",
            "mismatch",
            "invalid_response",
            "missing_credential",
            "verification_required",
            "no_readable_results",
            "javascript_required",
            "unavailable",
            "http_error",
            "rate_limited",
            "temporarily_unavailable",
            "timeout",
            "network_error",
            "internal_error",
            "config_error",
        ):
            return {"status": "worker_error"}
        # Never include URLs, headers, payloads or exception messages.
        safe = {"status": result["status"]}
        if type(result.get("cooldown")) is bool:
            safe["cooldown"] = result["cooldown"]
        for field in ("count", "http", "ai_count", "retry_after_seconds"):
            if type(result.get(field)) is int:
                safe[field] = result[field]
        return safe
    except subprocess.TimeoutExpired:
        return {"status": "timeout"}
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {"status": "worker_error"}


def revision():
    try:
        if not (ROOT / ".git").exists():
            return None
        return (
            subprocess.check_output(
                ["git", "rev-parse", "--short=12", "HEAD"],
                cwd=ROOT,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            .decode("ascii")
            .strip()
        )
    except (OSError, subprocess.SubprocessError):
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--only",
        nargs="+",
        choices=CHECKS,
        metavar="CHECK",
        help="Default: "
        + ", ".join(PUBLIC)
        + ". Optional catalogues: manga, novel, dmhy, "
        + ", ".join(PIXIV)
        + ". Private identity: bangumi-account, pixiv-account. Paid search: serper.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run the selected network checks. Otherwise only show the plan.",
    )
    parser.add_argument("--timeout", type=int, default=30, help="Seconds per provider, 1 to 120")
    parser.add_argument("--report", type=Path, help="Write a new UTF-8 JSON report")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= 120:
        parser.error("Timeout must be in 1..120")
    names = list(dict.fromkeys(args.only or PUBLIC))
    if args.worker:
        if not args.live or len(names) != 1 or args.report:
            parser.error("Worker requires one live check")
        if environment(names[0]) != dict(os.environ):
            parser.error("Worker requires an isolated environment")
        print(json.dumps(probe(names[0])))
        return 0
    report = dict(
        schema=1,
        version=__version__,
        revision=revision(),
        python=platform.python_version(),
        platform=sys.platform,
        started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        mode="live" if args.live else "plan",
        timeout_seconds=args.timeout,
        checks=[],
    )
    try:
        output = args.report.open("x", encoding="utf8") if args.report else nullcontext()
    except OSError:
        parser.error("Choose a new report file in an existing writable directory")
    with output as dest:
        for name in names:
            row = dict(name=name, query=CHECKS[name], access=ACCESS.get(name, "public"))
            if args.live:
                start = time.monotonic()
                row.update(run_one(name, args.timeout))
                row["elapsed_ms"] = round((time.monotonic() - start) * 1000)
            else:
                row["status"] = "planned"
            report["checks"].append(row)
        passed = sum(r["status"] == "passed" for r in report["checks"])
        report["summary"] = dict(
            selected=len(names), passed=passed, failed=len(names) - passed if args.live else 0
        )
        text = json.dumps(report, ensure_ascii=False, indent=2)
        if dest:
            dest.write(text + "\n")
        print(text)
    return int(bool(report["summary"]["failed"]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    sys.exit(main())
