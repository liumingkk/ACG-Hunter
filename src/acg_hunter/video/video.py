"""ACG Hunter: search, preview, verify or save one authorized online video."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError

from acg_hunter.video import platforms as p
from acg_hunter.video.acg import classify
from acg_hunter.video.platforms import Problem, need

CHUNK = 8 * 1024**2


def discover(a):
    from acg_hunter.research.google_search import google

    query = a.query.strip()
    need(1 <= len(query) <= 120 and "://" not in query, "输入公开关键词，分享链接请使用 preview")
    sites = list(p.SITES) if a.site == "all" else [a.site]
    out = []
    counts = Counter()
    providers = {}
    retry_after_seconds = None
    seen = set()
    paths = {
        "bilibili": "www.bilibili.com/video/",
        "douyin": "www.douyin.com/video/",
        "youtube": "www.youtube.com",
    }
    for site in sites:
        result = google("site:" + paths[site] + " " + query, a.lang, 10, allow_news=False)
        providers[site] = result["status"]
        if "retry_after_seconds" in result:
            retry_after_seconds = result["retry_after_seconds"]
            for remaining in sites:
                providers.setdefault(remaining, "skipped")
            break
        for row in result.get("items", []):
            try:
                s, key, part = p.identify(row["url"], False)
            except (ValueError, KeyError):
                continue
            if s != site or (site, key, part) in seen:
                continue
            seen.add((site, key, part))
            title = re.sub(r"(_哔哩哔哩_bilibili| - (抖音|YouTube))$", "", row["title"])
            verdict = classify({"title": title})
            counts[verdict["label"]] += 1
            if verdict["label"] == "acg" or (verdict["label"] == "review" and a.include_review):
                out.append(
                    dict(site=site, title=title, url=p.canonical(site, key, part), filter=verdict)
                )
    # Show candidates from each requested site even if the first site filled its quota.
    queues = [[row for row in out if row["site"] == site] for site in sites]
    out = [queue[i] for i in range(10) for queue in queues if i < len(queue)]
    out.sort(key=lambda x: x["filter"]["label"] != "acg")
    return dict(
        status="candidates"
        if out
        else "empty"
        if retry_after_seconds is None and "ok" in providers.values()
        else "error",
        providers=providers,
        retry_after_seconds=retry_after_seconds,
        counts=dict(counts),
        items=out[: a.limit],
        note="站点限定搜索仅按标题初筛，保存前按平台实际信息复核。",
    )


def media_header(resp, start, end):
    need(resp.headers.get("Content-Encoding", "identity") == "identity", "不支持压缩传输")
    mime = resp.headers.get_content_type()
    need(
        mime.startswith(("video/", "audio/"))
        or mime in ("application/octet-stream", "application/mp4"),
        "未取得视频数据，可能需要站内验证",
    )
    size = int(resp.headers.get("Content-Length") or 0)
    if resp.status == 200:
        need(start == 0 and size > 0, "无法验证完整文件长度")
        return size, size
    m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", resp.headers.get("Content-Range", ""))
    need(resp.status == 206 and m, "无效的分段响应")
    lo, hi, total = map(int, m.groups())
    need(lo == start and lo <= hi <= end and hi < total and size in (0, hi - lo + 1), "分段边界不一致")
    return hi - lo + 1, total


def measure(site, u):
    with p.request(u, site, True, "0-0") as resp:
        return media_header(resp, 0, 0)[1]


def transfer(site, url, path, left):
    pos = 0
    total = None
    etag = None
    with path.open("xb") as f:
        while total is None or pos < total:
            end = pos + CHUNK - 1 if total is None else min(total, pos + CHUNK) - 1
            with p.request(url, site, True, f"{pos}-{end}") as r:
                length, n = media_header(r, pos, end)
                need(n <= left and (not total or n == total), "资源超过容量上限或长度变化")
                stamp = r.headers.get("ETag") or r.headers.get("Last-Modified")
                need(not pos or etag == stamp, "分段版本变化")
                etag = stamp
                total = n
                need(length >= min(65536, n - pos), "服务端分段过小，已停止")
                need(shutil.disk_usage(path.parent).free > n - pos, "目标磁盘空间不足")
                remaining = length
                while remaining:
                    block = r.read(min(1024**2, remaining))
                    need(block, "视频传输中断")
                    f.write(block)
                    remaining -= len(block)
                pos += length
    with path.open("rb") as f:
        need(f.read(12)[4:8] in (b"ftyp", b"styp"), "媒体不是 MP4 容器")
    return total


def save(meta, fmt, a):
    need(a.authorized and a.dest, "保存前请核实授权并指定现有绝对目录")
    folder = Path(a.dest)
    need(folder.is_absolute() and folder.is_dir(), "请提供已存在的绝对目录")
    site = meta["site"]
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]', "_", meta["title"]).strip(" .")[
        :65
    ]
    suffix = "-P" + str(meta["part"]) if site == "bilibili" else ""
    target = folder.resolve() / f"{site}-{meta['id']}{suffix} {name}.mp4"
    need(not os.path.lexists(target), "同名文件已存在，未覆盖")
    budget = a.max_mib * 1024**2
    with tempfile.TemporaryDirectory(prefix=".acg-video-", dir=target.parent) as tmp:
        v, s, dest = [Path(tmp) / n for n in ("video.mp4", "audio.m4a", "output.mp4")]
        size = transfer(site, fmt["urls"][0], v, budget)
        if fmt["mode"] == "merge":
            size += transfer(site, fmt["urls"][1], s, budget - size)
            need(shutil.disk_usage(tmp).free > size + 1024**2, "合并所需空间不足")
            info = p.worker("mux.cjs", "merge", v, s, dest)
        else:
            dest = v
            info = p.worker("mux.cjs", "verify", dest)
        if a.exact:
            need(min(info["width"], info["height"]) == a.quality, "实际短边不符合指定画质，未保存")
        seconds = meta.get("duration") or 0
        if seconds:
            need(
                abs(info["video_seconds"] - seconds) <= max(4, seconds * 0.015),
                "文件与所选视频时长不符",
            )
        need(
            abs(info["video_seconds"] - info["audio_seconds"]) <= max(4, info["video_seconds"] * 0.015),
            "音视频轨道时长不一致",
        )
        need(dest.stat().st_size <= budget, "成品超出大小上限")
        h = hashlib.sha256()
        with dest.open("rb") as f:
            for block in iter(lambda: f.read(1024**2), b""):
                h.update(block)
        if os.name == "nt":
            dest.rename(target)
        else:
            os.link(dest, target)
    return dict(
        status="saved",
        path=str(target),
        bytes=target.stat().st_size,
        sha256=h.hexdigest(),
        actual=info,
        mode=fmt["mode"],
        url=meta["url"],
        filter=meta["filter"],
    )


def resolution(fmt):
    return min(fmt["height"], fmt["width"]) if fmt.get("width") else fmt["height"]


def actions(a):
    if a.cmd == "doctor":
        return dict(
            status="ready", **p.worker("mux.cjs", "doctor"), **p.worker("yt_extract.py", "doctor")
        )
    if a.cmd == "search":
        return discover(a)
    site, key, part = p.identify(a.video)
    if a.part:
        need(site == "bilibili", "分 P 只适用于 B 站")
        part = a.part
    if site == "bilibili":
        meta = p.bili(key, part)
    elif site == "douyin":
        meta, choices = p.douyin(key)
    else:
        meta, choices = p.youtube(key)
    meta.update(site=site, id=key, url=p.canonical(site, key, part), filter=classify(meta))
    if meta.get("restricted"):
        return dict(meta, status="restricted", note="内容受限、作者关闭下载或直播未结束")
    label = meta["filter"]["label"]
    if label == "excluded" or (label == "review" and not a.include_review):
        return dict(meta, status="filtered", note="未通过 ACG 筛选，疑似内容可人工复核")
    if site == "bilibili":
        choices = p.bili_streams(key, meta["cid"], a.quality)
    options = [
        f
        for f in choices
        if all(p.allowed(u, p.MEDIA[site]) for u in f["urls"])
        and (
            0 < resolution(f) <= a.quality
            or (not resolution(f) and site == "douyin" and a.quality == 4320)
        )
    ]
    options.sort(
        key=lambda f: (resolution(f), f["mode"] == "direct", str(f.get("codec")).startswith("avc")),
        reverse=True,
    )
    if a.cmd == "save" and a.exact:
        options = [x for x in options if resolution(x) == a.quality]
    if not options:
        return dict(
            meta,
            status="unavailable",
            note="指定画质范围内没有可验证的公开 MP4，可能需要登录或站点验证",
        )
    selected = options[0]
    if a.cmd == "save":
        if (selected.get("bytes_estimate") or 0) > a.max_mib * 1024**2:
            raise Problem("预估容量超过限制，请调整画质或容量上限")
        return save(meta, selected, a)
    public = {k: v for k, v in selected.items() if k != "urls"}
    if a.check:
        try:
            public["checked_bytes"] = sum(measure(site, u) for u in selected["urls"])
        except (OSError, Problem, HTTPException) as exc:
            return dict(
                meta,
                status="unavailable",
                selected=public,
                http=getattr(exc, "code", None),
                note="已取得视频信息，媒体地址校验失败，未保存",
            )
    return dict(
        meta,
        status="preview",
        selected=public,
        available_short_edges=sorted(set(map(resolution, options)), reverse=True),
        note="本次公开响应中的候选。预览不保存文件，不代表具有下载许可。",
    )


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    q = sub.add_parser("search")
    q.add_argument("query")
    q.add_argument("--site", choices=["all", *p.SITES], default="all")
    q.add_argument("--lang", choices=["zh", "ja", "en", "fr"], default="zh")
    q.add_argument("--limit", type=int, choices=range(1, 31), default=10)
    q.add_argument("--include-review", action="store_true")
    for cmd in ("preview", "save"):
        q = sub.add_parser(cmd)
        q.add_argument("video")
        q.add_argument("--part", type=int)
        q.add_argument(
            "--quality", choices=[360, 480, 720, 1080, 1440, 2160, 4320], type=int, default=4320
        )
        q.add_argument("--include-review", action="store_true")
        if cmd == "preview":
            q.add_argument("--check", action="store_true")
        else:
            q.add_argument("--exact", action="store_true", help="只保存指定画质档位")
            q.add_argument("--dest", required=True)
            q.add_argument("--authorized", action="store_true", required=True)
            q.add_argument("--max-mib", type=int, default=2048)
    a = parser.parse_args(argv)
    if getattr(a, "part", None) is not None and a.part < 1:
        parser.error("分 P 从 1 开始")
    if not 1 <= getattr(a, "max_mib", 1) <= 65536:
        parser.error("容量上限 1–65536 MiB")
    return a


def main():
    sys.stdout.reconfigure(encoding="utf8")
    try:
        result = actions(parse())
    except Problem as exc:
        result = dict(status="error", reason=str(exc))
    except HTTPError as exc:
        result = dict(
            status="error", http=exc.code, reason="平台或媒体地址不可用，请重新预览，遇到登录验证请停止"
        )
    except subprocess.TimeoutExpired:
        result = dict(status="error", reason="提取或合并超时")
    except (
        OSError,
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        HTTPException,
        OverflowError,
    ) as exc:
        result = dict(
            status="error", reason=type(exc).__name__, note="连接、磁盘或返回格式异常，未确认保存"
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["status"] not in ("ready", "preview", "saved", "candidates", "empty"))


def entry():
    sys.exit(main())


if __name__ == "__main__":
    entry()
