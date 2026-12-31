"""Command line interface for ACG Hunter."""

import argparse
import json
import os
import sqlite3
import sys
from http.client import HTTPException
from importlib import import_module, util
from urllib.error import HTTPError

from . import __version__
from .core.config import configure_network, data_dir, settings

COMMANDS = {
    "bangumi": "providers.bangumi.bangumi",
    "pixiv": "providers.pixiv.pixiv",
    "search-raw": "research.lookup",
    "google": "research.google_search",
    "wiki": "providers.wiki",
    "moegirl": "providers.moegirl",
    "baike": "providers.baike",
    "books": "downloaders.books",
    "video": "video.video",
    "video-install": "video.setup_runtime",
    "pixiv-login": "providers.pixiv.pixiv_client",
    "bangumi-login": "providers.bangumi.bangumi_auth",
    "vpn-status": "proxy.vpn_status",
    "vpn-ensure": "proxy.vpn_ensure",
    "vpn-run": "proxy.vpn_proxy",
}
SPECIAL = ["doctor", "search", "character", "person", "aliases", "dmhy", "download", "mcp"]


def emit(row):
    print(json.dumps(row, ensure_ascii=False, indent=2))
    return int(row.get("status") == "error" or bool(row.get("stopped_at")))


def doctor():
    from .downloaders.dmhy import RUNTIME as BT
    from .video.setup_runtime import RUNTIME, node

    return {
        "version": __version__,
        "python": sys.version.split()[0],
        "proxy": settings().mode(),
        "platform": sys.platform,
        "windows_vault_enabled": settings().vault and os.name == "nt",
        "video_files": bool(node() and (RUNTIME / "mediabunny.cjs").is_file()),
        "bt_files": (data_dir() / "runtime" / BT).is_dir(),
        "mcp_sdk": util.find_spec("mcp") is not None,
        "network_checked": False,
    }


def query(cmd, args):
    from . import api

    p = argparse.ArgumentParser(prog="acgh " + cmd)
    p.add_argument("keyword")
    if cmd == "search":
        p.add_argument("--kind", choices=api.bangumi.KINDS, default="subject")
    else:
        p.set_defaults(kind=cmd)
    p.add_argument("--lang", choices=api.wiki.LANGS, default="zh")
    p.add_argument("--work", "--context", default="")
    p.add_argument("--fail-fast", action="store_true", help="Stop at the first failure or miss")
    p.add_argument("--type", dest="media_type", choices=api.bangumi.TYPES)
    p.add_argument("--limit", type=int, default=settings().limit)
    p.add_argument("--subject-id", type=int)
    p.add_argument(
        "--stage", choices=["auto", "official", "primary", "secondary", "other"], default="auto"
    )
    for key in ("official-term", "zh-term", "wiki-term", "zh-work"):
        p.add_argument("--" + key)
    p.add_argument("--alias", action="append", default=[])
    return emit(api.search(**vars(p.parse_args(args))))


def execute(argv):
    from .normalization.characters import resolve

    if not argv or argv[0] in ("--help", "-h"):
        print(
            "ACG Hunter " + __version__ + "\nUsage: acgh COMMAND [OPTIONS]\n"
            "Research: search, character, person, aliases, search-raw, google, wiki, moegirl, baike\n"
            "Accounts: bangumi, pixiv, bangumi-login, pixiv-login\n"
            "Media: books, dmhy, video, video-install, download\n"
            "Tools: config, doctor, mcp serve, vpn-status, vpn-ensure, vpn-run\n"
            "Use acgh COMMAND --help for details. Account setup and video-install are interactive utilities."
        )
        return 0
    cmd, *args = argv
    if cmd in ("--version", "-V"):
        print(__version__)
        return 0
    if cmd not in COMMANDS and cmd not in SPECIAL:
        raise ValueError("Unknown command. Run acgh --help")
    if cmd == "doctor":
        return emit(doctor())
    if cmd == "aliases":
        p = argparse.ArgumentParser(prog="acgh aliases")
        p.add_argument("name")
        return emit({"matches": resolve(p.parse_args(args).name)})
    if cmd in ("search", "character", "person"):
        return query(cmd, args)
    if cmd == "download":
        from .downloaders.queue import dispatch

        return emit(dispatch(args))
    if cmd == "mcp":
        p = argparse.ArgumentParser(prog="acgh mcp")
        p.add_argument("action", choices=["serve"])
        p.add_argument("--personal", action="store_true", help="Expose read-only personal collections")
        opts = p.parse_args(args)
        if not util.find_spec("mcp"):
            raise ValueError("Install the mcp extra first")
        from .mcp.server import server

        server(opts.personal).run(transport="stdio")
        return 0
    if cmd in ("video-install", "bangumi-login", "pixiv-login"):
        argparse.ArgumentParser(prog="acgh " + cmd).parse_args(args)
    if cmd == "dmhy":
        cmd, args = "books", ["dmhy", *args]
    if cmd == "bangumi" and args[:1] == ["watching"]:
        args = ["collections", "--mine", "--state", "doing", *args[1:]]
    old = sys.argv
    try:
        sys.argv = ["acgh " + cmd, *args]
        return import_module("acg_hunter." + COMMANDS[cmd]).entry() or 0
    finally:
        sys.argv = old


def main(argv=None, *, workbuddy=False):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        args = sys.argv[1:] if argv is None else argv
        if args and args[0] == "config":
            from .core.backup import dispatch

            return emit(dispatch(args[1:]))
        configure_network(settings(workbuddy=workbuddy))
        return execute(args)
    except HTTPError as e:
        return emit(dict(status="error", http=e.code))
    except (sqlite3.Error, ValueError, HTTPException, OSError, LookupError, TypeError) as e:
        return emit(dict(status="error", reason=str(e) if type(e) is ValueError else type(e).__name__))
