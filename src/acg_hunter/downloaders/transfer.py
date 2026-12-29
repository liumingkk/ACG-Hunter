"""Bounded HTTP transfers with validator-bound range checkpoints and no-clobber publication."""

import hashlib
import ipaddress
import os
import re
import shutil
import socket
import stat
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from acg_hunter import USER_AGENT

UA = USER_AGENT
CHUNK = 4 * 1024**2
MAX = 2 * 1024**3
EXT = (".epub", ".pdf", ".cbz", ".txt", ".zip")
ERRORS = (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile)


def safe_url(url):
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or not p.hostname
        or p.username is not None
        or p.port not in (None, 443)
        or "\\" in url
        or any(ord(c) < 32 for c in url)
    ):
        raise ValueError("仅接受无账号信息的公开 HTTPS 地址")
    if any(not ipaddress.ip_address(r[4][0]).is_global for r in socket.getaddrinfo(p.hostname, 443)):
        raise ValueError("不接受内网或保留地址")
    return quote(p._replace(fragment="").geturl(), safe=":/?&=%+@,;~!-._()*'[]$")


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(
            req, fp, code, msg, headers, safe_url(urljoin(req.full_url, newurl))
        )


def open_url(url, headers=None):
    req = Request(
        safe_url(url), headers={"User-Agent": UA, "Accept-Encoding": "identity", **(headers or {})}
    )
    r = build_opener(Redirect).open(req, timeout=22)
    if r.headers.get("Content-Encoding", "identity").lower() != "identity":
        r.close()
        raise ValueError("服务端返回了不支持的传输编码")
    return r


def read(url, cap=6 * 1024**2):
    with open_url(url) as r:
        data = r.read(cap + 1)
        if len(data) > cap or not data or r.status != 200:
            raise ValueError("响应为空、被截断或超出大小限制")
        return data


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(256 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def filename(raw):
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]', "_", raw).strip(". ")
    if (
        not name
        or len(name) > 160
        or name.startswith(".")
        or re.match(r"^(CON|PRN|AUX|NUL|LPT\d|COM\d)(\.|$)", name, re.I)
    ):
        raise ValueError("请提供简短有效的文件名")
    if Path(name).suffix.lower() not in EXT:
        raise ValueError("仅支持 PDF、EPUB、CBZ、TXT 或 ZIP")
    return name


def paths(folder, name):
    p = Path(folder)
    if not p.is_absolute() or not p.is_dir():
        raise ValueError("需要用户指定且已存在的绝对目录")
    folder = p.resolve()
    target = folder / filename(name)
    if os.path.lexists(target):
        raise ValueError("同名文件已存在，请换名，未覆盖")
    return target


@contextmanager
def staging(target, identity):
    tag = hashlib.sha256((target.name + "|" + identity).encode()).hexdigest()[:20]
    folder = target.parent / (".acg-" + tag)
    folder.mkdir(exist_ok=True)
    if (
        folder.is_symlink()
        or folder.resolve() != folder
        or any(p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1 for p in folder.iterdir())
    ):
        raise ValueError("临时目录含异常链接或文件")
    with (folder / "lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield folder
    for item in folder.iterdir():
        if re.fullmatch(r"lock|ready|[0-9]+\.(part|tmp|sha)", item.name):
            item.unlink(missing_ok=True)
    if not any(folder.iterdir()):
        folder.rmdir()


def image_type(buf):
    if buf.startswith(b"\xff\xd8\xff") and buf.rstrip().endswith(b"\xff\xd9"):
        return ".jpg"
    if buf.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in buf[-16:]:
        return ".png"
    if (
        buf.startswith(b"RIFF")
        and buf[8:12] == b"WEBP"
        and int.from_bytes(buf[4:8], "little") + 8 == len(buf)
    ):
        return ".webp"
    raise ValueError("漫画页面不是完整 JPEG、PNG 或 WebP")


def validate(path, ext):
    size = path.stat().st_size
    if not 0 < size <= MAX:
        raise ValueError("文件为空或超出 2 GiB 上限")
    with path.open("rb") as f:
        start = f.read(4096)
        f.seek(max(0, size - 4096))
        tail = f.read()
    if start[:2] == b"MZ" or (
        ext == ".txt" and re.search(rb"<(?:!doctype html|html|head|body|script)\b", start, re.I)
    ):
        raise ValueError("收到网页、登录提示或程序，未保存为书籍")
    if ext == ".pdf":
        if not start.startswith(b"%PDF-") or b"%%EOF" not in tail:
            raise ValueError("PDF 文件头或结束标记不完整")
    elif ext == ".txt":
        if b"\x00" in start or start.lstrip().startswith((b"{", b"[")) and b'"error"' in start:
            raise ValueError("文本格式不符")
    else:
        if not start.startswith(b"PK\x03\x04"):
            raise ValueError("不是有效书籍压缩包")
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            if len(infos) > 20000 or sum(i.file_size for i in infos) > 4 * MAX:
                raise ValueError("压缩包展开体积或条目数过大")
            for item in infos:
                n = item.filename.replace("\\", "/")
                if (
                    n.startswith("/")
                    or ":" in n
                    or ".." in n.split("/")
                    or item.flag_bits & 1
                    or stat.S_ISLNK(item.external_attr >> 16)
                    or re.search(
                        r"\.(exe|msi|bat|cmd|ps1|vbs|lnk|scr|com|dll|hta|url|jar)$",
                        n.rstrip(". "),
                        re.I,
                    )
                ):
                    raise ValueError("压缩包包含不安全路径、加密条目或程序")
            if ext == ".epub":
                if (
                    "META-INF/container.xml" not in z.namelist()
                    or z.getinfo("mimetype").file_size > 64
                    or z.read("mimetype").strip() != b"application/epub+zip"
                ):
                    raise ValueError("EPUB 结构不完整")
            if ext == ".cbz" and not any(
                re.search(r"\.(jpg|jpeg|png|webp)$", i.filename, re.I) for i in infos
            ):
                raise ValueError("CBZ 中没有漫画页")
            if z.testzip():
                raise ValueError("压缩包 CRC 不匹配")


def publish(folder, target, expected=None, *, finalize=None):
    path = folder / "ready"
    validate(path, target.suffix.lower())
    result = {
        "status": "saved",
        "path": str(target),
        "bytes": path.stat().st_size,
        "sha256": digest(path),
    }
    if expected and result["sha256"] != expected.lower():
        raise ValueError("SHA-256 不匹配，未交付")
    with finalize(result) if finalize else nullcontext():
        if os.name == "nt":
            os.rename(path, target)
        else:
            os.link(path, target)
            path.unlink()
    return result


class RangeChanged(ValueError):
    pass


def retry(fn):
    for attempt in range(3):
        try:
            return fn()
        except HTTPError as e:
            if e.code not in (502, 503, 504) or e.headers.get("Retry-After") or attempt == 2:
                raise
        except (TimeoutError, ConnectionResetError, HTTPException):
            if attempt == 2:
                raise
        time.sleep(1 + attempt)


def checkpoint(folder, index, write):
    final = folder / f"{index}.part"
    sha = folder / f"{index}.sha"
    temp = folder / f"{index}.tmp"
    if final.exists() and sha.exists() and sha.read_text("ascii") == digest(final):
        return final
    retry(lambda: write(temp))
    temp.replace(final)
    sha.write_text(digest(final), "ascii")
    return final


def stream(response, path, expected=None, check=None):
    total = 0
    with path.open("wb") as out:
        while True:
            if check:
                check()
            block = response.read(128 * 1024)
            if not block:
                break
            total += len(block)
            if total > MAX or (expected is not None and total > expected):
                raise ValueError("下载超过预期大小")
            out.write(block)
    if expected is not None and total != expected:
        raise HTTPException("文件不完整")


def check_headers(r):
    if r.headers.get_content_type() in ("text/html", "application/json", "application/xhtml+xml"):
        raise ValueError("地址返回网页或接口数据，请查找实际文件链接")
    if int(r.headers.get("Content-Length") or 0) > MAX:
        raise ValueError("单个文件上限为 2 GiB")


def probe(url):
    try:
        r = open_url(url, {"Range": "bytes=0-0"})
    except HTTPError as e:
        if e.code not in (400, 416):
            raise
        r = open_url(url)
    with r:
        check_headers(r)
        tag = r.headers.get("ETag", "")
        if not tag.startswith('"'):
            tag = r.headers.get("Last-Modified", "")
        m = re.fullmatch(r"bytes 0-0/([1-9]\d*)", r.headers.get("Content-Range", ""))
        ok = bool(r.status == 206 and m and len(r.read(2)) == 1)
        size = int(m[1]) if ok else int(r.headers.get("Content-Length") or 0) if r.status == 200 else 0
        if size > MAX:
            raise ValueError("单个文件上限为 2 GiB")
        return size, tag, bool(ok and tag and size > CHUNK), r.headers.get_content_type()


def direct(url, target, workers, expected, save, check=None, *, finalize=None):
    size, tag, multi, mime = retry(lambda: probe(url))
    result = dict(bytes=size or None, mime=mime, segmented=multi, host=urlsplit(url).hostname)
    if not save:
        return dict(result, status="preview", path=str(target) if target else None)
    if size and shutil.disk_usage(target.parent).free < size * (2 if multi else 1):
        raise ValueError("磁盘空间不足")
    with staging(target, f"{url}|{size}|{tag}|{expected}") as folder:
        ready = folder / "ready"

        def chunk(i):
            if check:
                check()
            start = i * CHUNK
            end = min(start + CHUNK, size) - 1

            def load(path):
                with open_url(url, {"Range": f"bytes={start}-{end}", "If-Range": tag}) as r:
                    if (
                        r.status != 206
                        or r.headers.get("Content-Range") != f"bytes {start}-{end}/{size}"
                        or tag not in (r.headers.get("ETag"), r.headers.get("Last-Modified"))
                    ):
                        raise RangeChanged("分段响应不一致")
                    stream(r, path, end - start + 1, check)

            part = checkpoint(folder, i, load)
            if part.stat().st_size != end - start + 1:
                raise RangeChanged("分段大小不一致")
            return part

        if multi:
            try:
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    parts = list(pool.map(chunk, range((size + CHUNK - 1) // CHUNK)))
                with ready.open("wb") as out:
                    for part in parts:
                        with part.open("rb") as src:
                            shutil.copyfileobj(src, out)
            except HTTPError as exc:
                if exc.code not in (400, 416):
                    raise
                multi = False
            except RangeChanged:
                multi = False
        if not multi:

            def single():
                with open_url(url) as r:
                    check_headers(r)
                    if r.status != 200:
                        raise ValueError("未取得完整文件")
                    if tag and tag not in (r.headers.get("ETag"), r.headers.get("Last-Modified")):
                        raise ValueError("远端文件已变更，请重新核对")
                    stream(r, ready, size or int(r.headers.get("Content-Length") or 0) or None, check)

            retry(single)
        if check:
            check()
        return dict(
            publish(folder, target, expected, finalize=finalize), segmented=multi, host=result["host"]
        )
