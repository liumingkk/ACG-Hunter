import hashlib
import io
import json
import tempfile
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from acg_hunter.video import platforms as p
from acg_hunter.video import video as v
from acg_hunter.video.acg import classify

dy = "7366519453342813449"
bv = "BV1Dd4y1R7VS"
yt = "LOhfqjmasi0"
assert p.identify("https://www.bilibili.com/video/" + bv + "/?p=3&foo=1") == ("bilibili", bv, 3)
assert p.identify("抖音分享 https://www.douyin.com/video/" + dy + " 复制此文案")[1] == dy
for link in (
    "https://youtu.be/" + yt,
    "https://www.youtube.com/shorts/" + yt,
    "https://m.youtube.com/watch?v=" + yt + "&list=test",
):
    assert p.identify(link) == ("youtube", yt, 1)
for bad in (
    "https://www.youtube.com.example.com/watch?v=" + yt,
    "https://www.douyin.com@evil.org/video/" + dy,
    "file:///C:/data",
    "https://localhost/",
):
    try:
        p.identify(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(bad)
for title, expect in [
    ("国漫动画制作", "acg"),
    ("料理美食探店", "excluded"),
    ("我的一天", "review"),
    ("足球游戏攻略", "review"),
    ("动漫绘画教程", "acg"),
    ("アニメの声優", "acg"),
    ("Game of Thrones", "review"),
    ("新番原声 OST", "excluded"),
    ("游戏开发入门", "acg"),
    ("亲子游戏", "review"),
    ("股票预测 #动漫", "review"),
    ("漫画分镜", "acg"),
    ("Godot game engine", "acg"),
    ("鱿鱼游戏", "review"),
    ("Cosplay at Comiket", "acg"),
]:
    assert classify({"title": title})["label"] == expect, title
assert classify({"title": "探店", "tags": ["动漫"]})["label"] == "excluded"
assert classify({"title": "新片", "category": "Film & Animation"})["label"] == "review"
assert classify({"title": "hello", "category": "Gaming"})["label"] == "acg"
assert classify({"title": "篮球", "category": "Sports"})["label"] == "excluded"
print("PASS: site identity, URL restrictions and 19 ACG decisions")


class Response(io.BytesIO):
    def __init__(self, raw, lo, hi):
        super().__init__(raw[lo : hi + 1])
        self.status = 206
        self.headers = Message()
        self.headers["Content-Type"] = "video/mp4"
        self.headers["Content-Range"] = f"bytes {lo}-{min(hi, len(raw) - 1)}/{len(raw)}"
        self.headers["Content-Length"] = str(len(self.getvalue()))


def get(url, site, media, byte_range):
    assert p.allowed(url, p.MEDIA[site])
    path = Path(url.split("/")[-1])
    return Response(path.read_bytes(), *map(int, byte_range.split("-")))


def meta(**kw):
    return dict(title="动画素材测试", author="fixture", tags=[], duration=1, restricted=False, **kw)


v.CHUNK = 65536
with tempfile.TemporaryDirectory() as folder, patch.object(p, "request", get):
    with patch.object(
        p,
        "douyin",
        return_value=(meta(), [p.option(1920, dict(width=1080, url="https://v.douyinvod.com/va.mp4"))]),
    ):
        res = v.actions(v.parse(["preview", dy, "--check", "--quality", "1080"]))
        assert (
            "douyinvod" not in json.dumps(res)
            and res["selected"]["checked_bytes"] == Path("va.mp4").stat().st_size
        )
        args = v.parse(["save", dy, "--dest", folder, "--authorized"])
        out = v.actions(args)
        assert (
            out["status"] == "saved"
            and out["sha256"] == hashlib.sha256(Path("va.mp4").read_bytes()).hexdigest()
        )
        try:
            v.actions(args)
        except ValueError:
            pass
        else:
            raise AssertionError("overwrite")
    with (
        patch.object(p, "bili", return_value=meta(cid=1, part=2)),
        patch.object(
            p,
            "bili_api",
            return_value={
                "dash": {
                    "video": [
                        {"height": 720, "codecs": "avc1", "baseUrl": "https://v.bilivideo.com/vf.mp4"}
                    ],
                    "audio": [{"codecs": "mp4a", "baseUrl": "https://v.bilivideo.com/af.mp4"}],
                }
            },
        ),
    ):
        res = v.actions(v.parse(["save", bv, "--part", "2", "--dest", folder, "--authorized"]))
        assert res["actual"]["audio"] == "aac" and res["mode"] == "merge" and "-P2" in res["path"]
    real = p.worker

    def stub(script, *args):
        if script == "yt_extract.py":
            return dict(
                id=yt,
                title="Godot Tutorial",
                duration=1,
                formats=[
                    dict(
                        url="https://x.googlevideo.com/v.mp4",
                        ext="mp4",
                        acodec="none",
                        vcodec="avc1",
                        height=1080,
                    ),
                    dict(
                        url="https://x.googlevideo.com/a.mp4",
                        ext="m4a",
                        acodec="mp4a",
                        vcodec="none",
                        height=0,
                    ),
                    dict(
                        url="https://x.googlevideo.com/va.mp4",
                        ext="mp4",
                        acodec="mp4a",
                        vcodec="avc1",
                        height=360,
                    ),
                ],
            )
        return real(script, *args)

    with patch.object(p, "worker", stub):
        res = v.actions(v.parse(["preview", yt, "--quality", "360"]))
        assert res["selected"]["mode"] == "direct"
        res = v.actions(v.parse(["save", yt, "--dest", folder, "--authorized"]))
        assert res["actual"]["video"] == "avc" and res["mode"] == "merge"
    for label, status in [("股票", "filtered"), ("无提示", "filtered"), ("动画", "restricted")]:
        m = meta()
        m.update(title=label, restricted=status == "restricted")
        with patch.object(p, "douyin", return_value=(m, [])):
            assert v.actions(args)["status"] == status
    with patch.object(
        p, "douyin", return_value=(meta(), [p.option(720, dict(url="https://v.douyinvod.com/v.mp4"))])
    ):
        try:
            v.actions(v.parse(["save", "123456789123456789", "--dest", folder, "--authorized"]))
        except p.Problem:
            pass
        else:
            raise AssertionError("silent video accepted")
    assert len(list(Path(folder).iterdir())) == 3
    with patch.object(
        p, "request", lambda u, s, m, r: Response(b"1234ftyp" + b"0" * 140000, *map(int, r.split("-")))
    ):
        assert v.transfer("youtube", "", Path(folder) / "test", 200000) == 140008
print(
    "PASS: all 3 save pipelines, direct bytes, chunking, mux normal + fragmented, no overwrite, silent/restricted/filtered rejection"
)
