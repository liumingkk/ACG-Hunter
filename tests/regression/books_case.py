import hashlib
import io
import re
import tempfile
import zipfile
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from xml.etree import ElementTree as XML

from acg_hunter.downloaders import books, sources
from acg_hunter.downloaders import transfer as tx

rng = b"%PDF-1.7\n" + b"a" * (tx.CHUNK * 2 + 40) + b"\n%%EOF"
sha = hashlib.sha256(rng).hexdigest()
url = "https://example.org/book.pdf"


class Response(io.BytesIO):
    def __init__(self, data, status=200, content_range=None):
        super().__init__(data)
        self.status = status
        h = Message()
        h["Content-Type"] = "application/pdf"
        h["ETag"] = '"abc"'
        h["Content-Length"] = str(len(data))
        if content_range:
            h["Content-Range"] = content_range
        self.headers = h


reads = []


def stream(url, headers=None):
    r = (headers or {}).get("Range")
    if not r or mode == "single":
        return Response(rng)
    a, b = map(int, re.findall(r"\d+", r))
    if b:
        reads.append(a)
        if mode == "interrupt" and a == tx.CHUNK:
            raise HTTPError(url, 403, "", {}, None)
        if mode == "bad":
            return Response(rng[a : b + 1], 206, "bytes 1-7/800")
    return Response(rng[a : b + 1], 206, f"bytes {a}-{b}/{len(rng)}")


def must_fail(action):
    try:
        action()
    except (ValueError, HTTPError, FileExistsError):
        return
    raise AssertionError("expected failure")


with tempfile.TemporaryDirectory() as folder:
    d = Path(folder)
    with patch.object(tx, "open_url", stream):
        mode = "interrupt"
        must_fail(lambda: tx.direct(url, d / "test.pdf", 1, sha, True))
        assert not (d / "test.pdf").exists()
        mode = "multi"
        reads.clear()
        result = tx.direct(url, d / "test.pdf", 3, sha, True)
        assert result["sha256"] == sha and result["segmented"] and 0 not in reads
        must_fail(lambda: tx.paths(folder, "test.pdf"))
        for mode in ("bad", "single"):
            out = tx.direct(url, d / (mode + ".pdf"), 2, sha, True)
            assert out["sha256"] == sha and not out["segmented"]
        must_fail(lambda: tx.direct(url, d / "checksum.pdf", 1, "a" * 64, True))
        assert not (d / "checksum.pdf").exists()
    for ext in (".txt", ".epub", ".pdf"):
        p = d / ("invalid" + ext)
        p.write_bytes(b"<!DOCTYPE html><html>login</html>")
        must_fail(lambda: tx.validate(p, ext))
    for x in (
        "http://example.org",
        "https://127.0.0.1/",
        "https://user:password@example.org",
        "file:///C:/foo",
    ):
        must_fail(lambda: tx.safe_url(x))
    for x in ("nul.pdf", "x.cmd", "foo.exe"):
        must_fail(lambda: tx.filename(x))
    with zipfile.ZipFile(d / "evil.zip", "w") as z:
        z.writestr("../foo.cmd", "text")
    must_fail(lambda: tx.validate(d / "evil.zip", ".zip"))
    books.epub(
        d / "handmade.epub",
        "A & B",
        "C",
        ["title & heading", "<body>\ntext", "https://example.org"]
        if False
        else [("title & heading", "<body>\ntext", "https://example.org")],
    )
    tx.validate(d / "handmade.epub", ".epub")
    with zipfile.ZipFile(d / "handmade.epub") as z:
        for n in z.namelist()[1:]:
            XML.fromstring(z.read(n))
    assert books.chapter_numbers("2-4,6", 8) == [2, 3, 4, 6]
    must_fail(lambda: books.chapter_numbers("1-12", 11))
    assert books.Body()
    sid = "10000000-0000-0000-0000-000000000000"
    cid = "20000000-0000-0000-0000-000000000000"
    args = SimpleNamespace(
        series=sid,
        chapter_id=cid,
        lang="zh",
        volume="1",
        chapter="1",
        save=True,
        authorized=True,
        dest=folder,
        name="test.cbz",
    )

    def md(path):
        if path.startswith("/chapter/"):
            return {
                "data": {
                    "id": cid,
                    "relationships": [{"type": "manga", "id": sid}],
                    "attributes": dict(translatedLanguage="zh", volume="1", chapter="1", pages=3),
                }
            }
        if path.startswith("/manga/"):
            return {"data": {"id": sid, "attributes": {"title": {"zh": "书"}}}}
        return dict(
            baseUrl="https://node.mangadex.network",
            chapter={"hash": "ab12", "data": ["1.jpg", "2.jpg", "3.jpg"]},
        )

    import base64

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    count = []

    def pages(url, cap):
        count.append(url)
        if url.endswith("2.jpg") and broken:
            return b"<html>bot</html>"
        return png

    with (
        patch.object(sources, "dex", md),
        patch.object(tx, "read", pages),
        patch.object(books.time, "sleep", lambda x: None),
    ):
        args.volume = "2"
        must_fail(lambda: books.manga(args))
        args.volume = "1"
        broken = True
        must_fail(lambda: books.manga(args))
        assert not (d / "test.cbz").exists()
        count.clear()
        broken = False
        assert books.manga(args)["pages"] == 3 and len(count) == 2
        with zipfile.ZipFile(d / "test.cbz") as z:
            assert z.namelist() == ["0001.png", "0002.png", "0003.png"]
print(
    "PASS: segmented resume, fallback, checksums, unsafe content, incomplete CBZ, edition guards, EPUB, chapter selection"
)
