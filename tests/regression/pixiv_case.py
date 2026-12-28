import json
import os
import tempfile
from unittest.mock import patch

from acg_hunter.providers.pixiv import pixiv as app
from acg_hunter.providers.pixiv import pixiv_client as pc
from acg_hunter.providers.pixiv.works import resolve


def run(*args):
    return app.run(app.parse(args))


session = "123_" + "fixture" * 3


def fake_html(uid):
    state = {"userData": {"self": {"id": uid}}, "api": {"token": "fixture-only"}}
    page = {
        "props": {
            "pageProps": {"serverSerializedPreloadedState": json.dumps(state), "isLoggedIn": True}
        }
    }
    return '<script id="__NEXT_DATA__" type="application/json">' + json.dumps(page) + "</script>"


for code in [
    fake_html("123"),
    """<meta name="global-data" content='{"userData":{"id":123},"token":"fixture-only"}'>""",
]:
    identity = pc.Identity()
    identity.feed(code)
    assert identity.verify("123") == "fixture-only"
    try:
        identity.verify("999")
    except ValueError:
        pass
    else:
        raise AssertionError("wrong uid")


class Reply:
    status = 200

    def __init__(self, s):
        self.s = s.encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, n):
        return self.s


class Site:
    def __init__(self, kind):
        self.kind = kind
        self.family = "novel" if kind == "novel" else "illust"
        self.id = "789"
        self.item = {
            "id": self.id,
            "title": "fixture",
            "userId": "99",
            "userName": "test",
            "tags": ["test"],
            "illustType": int(kind == "manga"),
            "xRestrict": 0,
            "bookmarkData": None,
            "likeData": False,
        }
        self.writes = []
        self.timeout = False

    def open(self, r, timeout):
        h = dict((k.lower(), v) for k, v in r.header_items())
        assert r.full_url.startswith("https://www.pixiv.net/") and h["cookie"] == "PHPSESSID=" + session
        path = r.full_url.split("pixiv.net")[1].split("?")[0]
        if path == "/":
            return Reply(fake_html("123"))
        obj = {}
        if r.data:
            assert h["x-csrf-token"] == "fixture-only"
            payload = json.loads(r.data)
            self.writes.append((path, payload))
            assert path.startswith("/ajax/" + self.family + "s/")
            if self.timeout:
                raise TimeoutError()
            if path.endswith("/add"):
                assert payload[self.family + "_id"] == 789
                self.item["bookmarkData"] = {"id": "222", "private": bool(payload["restrict"])}
                self.details = {"tags": payload["tags"], "comment": payload["comment"]}
            elif path.endswith("/edit_restrict"):
                assert payload["bookmarkIds"] == ["222"]
                self.item["bookmarkData"]["private"] = payload["bookmarkRestrict"] == "private"
            elif path.endswith("/remove"):
                assert payload["bookmarkIds"] == ["222"]
                self.item["bookmarkData"] = None
            elif path.endswith("/like"):
                assert payload == {self.family + "_id": "789"}
                self.item["likeData"] = True
            else:
                raise AssertionError(path)
        elif path == "/ajax/" + self.family + "/789":
            obj = self.item
        elif path.endswith("/bookmarkData"):
            obj = self.details
        elif path.endswith("/bookmarks"):
            obj = {"works": [self.item], "total": 1, "bookmarkTags": {"222": self.details["tags"]}}
        elif path == "/ajax/user/123":
            obj = {"name": "test", "userId": "123"}
        else:
            raise AssertionError(path)
        return Reply(json.dumps(dict(body=obj, error=False)))


for kind in ("illust", "manga", "novel"):
    site = Site(kind)
    target = kind + ":789"
    apply = ["--apply", "--account", "123"]
    with (
        patch.object(pc, "build_opener", return_value=site),
        patch.object(app, "credential", return_value=session),
    ):
        assert run("status")["status"] == "connected"
        assert run("me")["uid"] == "123"
        assert run("bookmark", "add", target)["status"] == "preview"
        assert run("bookmark", "add", target, "--apply", "--account", "9")["status"] == "error"
        assert run("bookmark", "add", target, "--apply")["status"] == "error"
        assert run("like", "add", target, *apply)["status"] == "error"
        assert not site.writes
        assert (
            run("bookmark", "add", target, *apply, "--tag", "aaa", "--comment", "keep")["status"]
            == "verified"
        )
        assert run("bookmark", "add", target, *apply)["status"] == "unchanged"
        assert run("bookmark", "get", target)["current"]["visibility"] == "private"
        assert run("bookmarks", kind, "--visibility", "private")["items"][0]["bookmark_tags"] == ["aaa"]
        assert (
            run("bookmark", "update", target, "--visibility", "public", *apply)["status"] == "verified"
        )
        assert run("bookmark", "update", target, "--tag", "bbb", *apply)["status"] == "verified"
        assert site.details == {"tags": ["bbb"], "comment": "keep"}
        assert run("bookmark", "update", target, "--comment", "new", *apply)["status"] == "verified"
        assert site.details == {"tags": ["bbb"], "comment": "new"}
        assert run("bookmark", "remove", target, *apply)["status"] == "verified"
        assert not run("like", "get", target)["liked"]
        assert run("like", "add", target, *apply, "--irreversible")["status"] == "verified"
        assert run("like", "add", target, *apply, "--irreversible")["status"] == "unchanged"
        assert len(site.writes) == 6
        site.item["likeData"] = False
        site.timeout = True
        result = run("like", "add", target, *apply, "--irreversible")
        assert result["status"] == "unverified" and len(site.writes) == 7 and session not in str(result)
with (
    tempfile.TemporaryDirectory() as d,
    patch.dict(os.environ, ACGH_HOME=d),
    patch.object(app, "credential", side_effect=AssertionError()),
):
    assert run("favorites", "add", "novel:789")["status"] == "preview"
    for k in ["novel:789", "illust:789"]:
        assert run("favorites", "add", k, "--apply")["status"] == "local_saved"
    assert run("favorites", "update", "novel:789", "--note", "星", "--apply")["status"] == "local_saved"
    assert run("favorites", "get", "novel:789")["current"]["note"] == "星"
    assert len(run("favorites", "list")["items"]) == 2
    assert run("favorites", "remove", "novel:789", "--apply")["status"] == "local_saved"
    assert len(run("favorites", "list")["items"]) == 1
for bad in [
    "https://evil.org/artworks/12",
    "https://www.pixiv.net@evil.org/artworks/12",
    "illust:0",
    "https://www.pixiv.net/novel/show.php?id=12&id=23",
]:
    try:
        resolve(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(bad)
print(
    "PASS: login identity x2, UID guards, 21 mock submissions, merge/visibility/likes/readback, no retries, no credential output, local favorites, URL scope"
)
