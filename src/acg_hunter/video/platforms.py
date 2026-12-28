"""Public video metadata and short-lived stream selection. Never print stream URLs."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from acg_hunter import USER_AGENT
from acg_hunter.video.setup_runtime import RUNTIME, node

HERE = Path(__file__).resolve().parent
SITES = {
    "bilibili": ("bilibili.com", "b23.tv"),
    "douyin": ("douyin.com", "iesdouyin.com"),
    "youtube": ("youtube.com", "youtu.be"),
}
MEDIA = {
    "bilibili": ("bilivideo.com", "bilivideo.cn", "bilivideo.net", "hdslb.com"),
    "douyin": (
        "douyinvod.com",
        "douyin.com",
        "snssdk.com",
        "bytecdn.cn",
        "bytevcloud.com",
        "ixigua.com",
        "amemv.com",
    ),
    "youtube": ("googlevideo.com",),
}
BV = r"BV[0-9A-Za-z]{10}"
DY = r"\d{15,22}"
YT = r"[\w-]{11}"
UA = USER_AGENT
MOBILE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 " + UA
)


class Problem(ValueError):
    pass


def need(value, msg):
    if not value:
        raise Problem(msg)
    return value


def allowed(url, hosts):
    p = urlsplit(url)
    return (
        p.scheme == "https"
        and not p.username
        and not p.password
        and "@" not in p.netloc
        and p.port in (None, 443)
        and not re.search(r"[\\\x00-\x20]", url)
        and any(p.hostname == h or (p.hostname or "").endswith("." + h) for h in hosts)
    )


class Redirect(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        need(allowed(urljoin(req.full_url, newurl), self.hosts), "站外跳转已停止")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url, site, media=False, byte_range=None):
    hosts = (MEDIA if media else SITES)[site]
    need(allowed(url, hosts), "仅接收指定平台的 HTTPS 地址")
    headers = {
        "User-Agent": MOBILE if site == "douyin" else UA,
        "Accept-Encoding": "identity",
        "Referer": "https://www." + SITES[site][0] + "/",
    }
    if byte_range:
        headers["Range"] = "bytes=" + byte_range
    return build_opener(Redirect(hosts)).open(Request(url, headers=headers), timeout=25)


def read(url, site):
    with request(url, site) as resp:
        data = resp.read(8000001)
        need(resp.status == 200 and 0 < len(data) <= 8000000, "页面为空或过大")
        return data.decode("utf8")


def canonical(site, key, part=1):
    if site == "bilibili":
        return f"https://www.bilibili.com/video/{key}/?p={part}"
    if site == "douyin":
        return "https://www.douyin.com/video/" + key
    return "https://www.youtube.com/watch?v=" + key


def identify(raw, expand=True):
    raw = raw.strip()
    for site, pat in (("bilibili", BV), ("douyin", DY), ("youtube", YT)):
        if re.fullmatch(pat, raw, re.ASCII):
            return site, raw, 1
    found = re.search(r"https?://[a-zA-Z0-9./_?=%&:+~#-]+", raw)
    need(found, "请传 BV 号、抖音视频 ID、YouTube 视频 ID 或分享链接")
    url = re.sub("^http:", "https:", found[0]).rstrip(".")
    site = next((k for k, v in SITES.items() if allowed(url, v)), None)
    need(site, "仅支持 B 站、抖音、YouTube")
    p = urlsplit(url)
    if expand and p.hostname in ("b23.tv", "v.douyin.com"):
        with request(url, site) as resp:
            return identify(resp.url, False)
    q = parse_qs(p.query)

    def arg(k):
        return q.get(k, [""])[0]

    if site == "bilibili":
        m = re.fullmatch(r"/video/(" + BV + r")/?", p.path)
        need(m, "需要普通 BV 视频链接")
        part = int(arg("p") or 1)
        need(part > 0, "分 P 从 1 开始")
        return site, m[1], part
    if site == "douyin":
        m = re.fullmatch(r"/(?:share/)?video/(" + DY + r")/?", p.path)
        key = m[1] if m else arg("modal_id") or arg("vid")
        need(re.fullmatch(DY, key), "需要抖音单视频分享链接")
    else:
        path = p.path.strip("/")
        key = (
            path
            if p.hostname == "youtu.be"
            else arg("v")
            if path == "watch"
            else re.sub("^(shorts|embed|live)/", "", path)
        )
        need(re.fullmatch(YT, key, re.ASCII), "需要 YouTube 视频或 Shorts 链接")
    return site, key, 1


def worker(script, *args):
    js = node()
    need(js and (RUNTIME / "mediabunny.cjs").is_file(), "请先运行 setup_runtime.py")
    cmd = (
        [
            sys.executable,
            "-I",
            "-B",
            "-X",
            "utf8",
            str(HERE / (script + ".worker")),
            str(RUNTIME),
            str(js),
        ]
        if script.endswith(".py")
        else [str(js), str(HERE / script), str(RUNTIME / "mediabunny.cjs")]
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in (
            "SYSTEMROOT",
            "WINDIR",
            "USERPROFILE",
            "TEMP",
            "TMP",
            "LOCALAPPDATA",
            "APPDATA",
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "NO_PROXY",
            "SYSTEMDRIVE",
        )
    }
    env["PATH"] = (
        str(js.parent) + os.pathsep + str(Path(env.get("SystemRoot", r"C:\Windows")) / "System32")
    )
    env["YTDLP_NO_PLUGINS"] = "1"
    result = subprocess.run(
        cmd + list(map(str, args)),
        env=env,
        capture_output=True,
        encoding="utf8",
        errors="replace",
        timeout=100 if script.endswith(".py") else 1800,
    )
    need(
        not result.returncode and result.stdout.strip(),
        "YouTube 解析器运行失败"
        if script.endswith(".py")
        else "MP4 合并或校验失败，请检查是否含有效音视频轨道",
    )
    return json.loads(result.stdout)


def stream(row):
    return row.get("baseUrl") or row.get("base_url") or row.get("url") or ""


def option(height, video, audio=None):
    return dict(
        height=int(height or 0),
        width=int(video.get("width") or 0),
        urls=[stream(x) for x in ([video, audio] if audio else [video])],
        mode="merge" if audio else "direct",
        codec=video.get("codecs") or video.get("vcodec"),
        bytes_estimate=sum(
            (x.get("size") or x.get("filesize") or x.get("filesize_approx") or 0)
            for x in [video, audio]
            if x
        )
        or None,
    )


def bili_api(endpoint, **args):
    data = json.loads(
        read("https://api.bilibili.com/x/" + endpoint + "?" + urlencode(args), "bilibili")
    )
    need(
        data.get("code") == 0 and data.get("data") is not None,
        "B 站请求失败，可能需登录或站内验证，代码 " + str(data.get("code")),
    )
    return data["data"]


def bili(key, part):
    data = bili_api("web-interface/view", bvid=key)
    need(data["bvid"] == key, "视频标识不一致")
    pages = data["pages"]
    need(1 <= part <= len(pages), "分 P 超出范围")
    page = pages[part - 1]
    rights = data.get("rights") or {}
    try:
        tags = [t["tag_name"] for t in bili_api("tag/archive/tags", bvid=key)][:18]
    except (OSError, ValueError, KeyError, TypeError):
        tags = []
    restricted = (
        rights.get("download") == 0
        or any(rights.get(k) for k in ["pay", "arc_pay", "ugc_pay", "ugc_pay_preview"])
        or data.get("is_upower_exclusive")
    )
    meta = dict(
        title=data["title"],
        author=data["owner"]["name"],
        part=part,
        parts=len(pages),
        part_title=page["part"],
        duration=page["duration"],
        category=data.get("tname") or data.get("tname_v2") or "",
        tags=tags,
        cid=page["cid"],
        restricted=bool(restricted),
    )
    return meta


def bili_streams(key, cid, limit):
    levels = {16: 360, 32: 480, 64: 720, 74: 720, 80: 1080, 112: 1080, 116: 1080, 120: 2160, 127: 4320}
    qn = max((16, 32, 64, 80, 120), key=lambda n: levels[n] if levels[n] <= limit else -1)
    out = []
    for mode in (0, 4048):
        try:
            data = bili_api("player/playurl", bvid=key, cid=cid, qn=qn, fnval=mode, fnver=0)
        except (OSError, ValueError):
            if out:
                break
            raise
        if data.get("is_preview") or data.get("is_drm"):
            raise Problem("该条目只提供预览或受保护内容")
        direct = data.get("durl") or []
        h = levels.get(data.get("quality"))
        if (
            not out
            and len(direct) == 1
            and str(data.get("format", "")).startswith("mp4")
            and h
            and h <= limit
        ):
            out.append(option(h, direct[0]))
            if h >= levels[qn]:
                break
        dash = data.get("dash") or {}
        aa = [x for x in dash.get("audio") or [] if (x.get("codecs") or "").startswith("mp4a")]
        if aa:
            audio = max(aa, key=lambda x: x.get("bandwidth", 0))
            for v in dash.get("video") or []:
                if (v.get("codecs") or "").startswith(("avc", "hev", "hvc", "av01")):
                    out.append(option(v.get("height"), v, audio))
        if dash or (out and out[0]["height"] >= levels[qn]):
            break
    return out


def douyin(key):
    raw = read("https://www.iesdouyin.com/share/video/" + key + "/", "douyin")
    marker = re.search(r"(?:window\.)?_ROUTER_DATA\s*=\s*", raw)
    need(marker, "抖音未返回公开分享数据，可能需要验证")
    doc = json.JSONDecoder().raw_decode(raw[marker.end() :])[0]
    groups = [(x or {}).get("videoInfoRes") or {} for x in doc["loaderData"].values()]
    item = next(
        (row for g in groups for row in g.get("item_list") or [] if str(row.get("aweme_id")) == key),
        None,
    )
    need(item, "分享页已失效或仅限站内查看")
    need(not item.get("images"), "图集暂不支持，请使用视频链接")
    video = item["video"]
    title = item.get("desc") or ""
    controls = [item, item.get("video_control") or {}, item.get("status") or {}, video]
    restricted = any(
        c.get("prevent_download")
        or c.get("allow_download") in (False, 0)
        or c.get("download_setting") in (3, "3")
        or c.get("is_drm")
        or c.get("is_private")
        for c in controls
    )
    meta = dict(
        title=title,
        author=(item.get("author") or {}).get("nickname"),
        tags=re.findall(r"#([^\s#]+)", title)[:20],
        category="",
        duration=(video.get("duration") or 0) / 1000,
        restricted=bool(restricted),
    )
    choices = []
    for v in [video] + (video.get("bit_rate") or []):
        addr = v.get("download_addr") or v.get("play_addr") or {}
        url = next((u for u in addr.get("url_list") or [] if allowed(u, MEDIA["douyin"])), None)
        if url:
            choices.append(
                option(
                    v.get("height") or addr.get("height"),
                    dict(url=url, width=v.get("width") or addr.get("width")),
                )
            )
    return meta, choices


def youtube(key):
    data = worker("yt_extract.py", key)
    need(not data.get("error"), data.get("error"))
    need(data.get("id") == key, "YouTube 视频标识不一致")
    restricted = (
        data.get("is_live")
        or data.get("live_status") in ("is_upcoming", "post_live")
        or data.get("availability") not in (None, "public", "unlisted")
    )
    meta = dict(
        title=data["title"],
        author=data.get("channel") or data.get("uploader"),
        duration=data.get("duration"),
        category=" / ".join(data.get("categories") or []),
        tags=(data.get("tags") or [])[:25],
        restricted=bool(restricted),
    )
    formats = [
        x
        for x in data["formats"]
        if not x.get("has_drm")
        and x.get("protocol") in (None, "https")
        and allowed(x.get("url") or "", MEDIA["youtube"])
        and x.get("ext") in ("mp4", "m4a")
    ]
    audio = max(
        (x for x in formats if x.get("vcodec") == "none" and str(x.get("acodec")).startswith("mp4a")),
        key=lambda x: (x.get("language_preference") or 0, x.get("abr") or x.get("tbr") or 0),
        default=None,
    )
    out = []
    for v in formats:
        if not str(v.get("vcodec")).startswith(("avc", "av01", "hev", "hvc")):
            continue
        if v.get("acodec") == "none":
            if audio:
                out.append(option(v["height"], v, audio))
        elif v.get("acodec"):
            out.append(option(v["height"], v))
    return meta, out
