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


# Diagnostic branch only. Replay RC2's raw path separately from the command test.
with tempfile.TemporaryDirectory() as raw_folder, patch.object(tx, "open_url", stream):
    raw = Path(raw_folder)
    resolved = raw.resolve(strict=True)
    print(
        "PATH_PROBE",
        f"same_directory={raw.samefile(resolved)}",
        f"changed={raw != resolved}",
        f"short_name={bool(re.search(r'~[0-9]', str(raw)))}",
        f"var_to_private={raw.is_relative_to('/var') and resolved.is_relative_to('/private/var')}",
        flush=True,
    )
    for mode, workers in [("interrupt", 1), ("multi", 3)]:
        reads.clear()
        try:
            tx.direct(url, raw / "test.pdf", workers, sha, True)
        except ValueError as exc:
            (stage,) = raw.glob(".acg-*")
            print(
                "RAW_PROBE",
                mode,
                type(exc).__name__,
                f"stage_symlink={stage.is_symlink()}",
                f"stage_changed={stage.resolve() != stage}",
                f"empty={not any(stage.iterdir())}",
                f"ranges={len(reads)}",
                flush=True,
            )
            assert str(exc) == "临时目录含异常链接或文件"
            assert not stage.is_symlink() and stage.resolve() != stage
            assert not any(stage.iterdir()) and not reads
        except HTTPError as exc:
            print("RAW_PROBE", mode, f"HTTP={exc.code}", f"ranges={len(reads)}", flush=True)
            assert mode == "interrupt" and exc.code == 403 and raw == resolved
        else:
            print("RAW_PROBE", mode, "saved", f"ranges={len(reads)}", flush=True)
            assert mode == "multi" and raw == resolved and tx.digest(raw / "test.pdf") == sha
    reads.clear()


with tempfile.TemporaryDirectory() as folder:
    d = Path(folder).resolve(strict=True)
    with patch.object(tx, "open_url", stream):
        # Exercise the same destination handling as the books file command.
        args = SimpleNamespace(
            dest=folder, name="test.pdf", url=url, workers=1, sha256=sha, save=True, authorized=True
        )
        mode = "interrupt"
        try:
            books.file(args)
        except HTTPError as exc:
            assert exc.code == 403
        else:
            raise AssertionError("Expected the second range request to fail with HTTP 403")
        assert reads[:2] == [0, tx.CHUNK]
        (first_part,) = d.glob(".acg-*/0.part")
        assert first_part.stat().st_size == tx.CHUNK
        assert first_part.with_suffix(".sha").read_text("ascii") == tx.digest(first_part)
        assert not (d / "test.pdf").exists()
        mode = "multi"
        reads.clear()
        args.workers = 3
        result = books.file(args)
        assert tx.CHUNK in reads and 0 not in reads
        assert result["sha256"] == sha and result["segmented"]
        assert tx.digest(d / "test.pdf") == sha
        print(
            "COMMAND_PROBE HTTP=403 checkpoint_verified=True first_chunk_reused=True sha256_verified=True",
            flush=True,
        )
        must_fail(lambda: tx.paths(folder, "test.pdf"))
        for mode in ("bad", "single"):
            out = tx.direct(url, tx.paths(folder, mode + ".pdf"), 2, sha, True)
            assert out["sha256"] == sha and not out["segmented"]
        wrong_hash_target = tx.paths(folder, "checksum.pdf")
        try:
            tx.direct(url, wrong_hash_target, 1, "a" * 64, True)
        except ValueError as exc:
            assert "SHA-256" in str(exc)
        else:
            raise AssertionError("Expected the checksum mismatch to prevent publication")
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
