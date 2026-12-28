import contextlib
import io
import json
import sys
from copy import deepcopy
from unittest.mock import patch
from urllib.error import HTTPError

from acg_hunter.providers.bangumi import bangumi, community, p1

key = "test-fake-credential"
testuser = {"id": 1, "username": "Alice", "nickname": "alice"}
directory = {"uid": 1, "title": "test", "id": 201, "total": 2, "desc": "test"}
wiki = dict(id=10, name="original", summary="abc", locked=False, redirect=0)
privacy = dict(
    settings={"privateMessage": "all", "follow": "all"}, preferences={"showNsfwSubject": False}
)
notes = [dict(id=1, unread=True), dict(id=2, unread=True)]
blocked = []
following = []
post = {"id": 11, "topic": {"id": 20, "title": "test"}, "creatorID": 1, "content": "initial"}
writes = []


def call(auth, path, method="GET", body=None, **kw):
    assert auth == key
    if method != "GET":
        assert method in ("DELETE", "PUT", "POST", "PATCH")
        writes.append((method, path, deepcopy(body)))
    if path == "/me":
        return deepcopy(testuser)
    if path == "/indexes/201":
        if not directory:
            raise HTTPError("test", 404, "", {}, None)
        if method == "DELETE":
            directory.clear()
            return {}
        return deepcopy(directory)
    if path == "/notify":
        return dict(
            data=deepcopy([x for x in notes if not kw.get("unread") or x["unread"]]), total=len(notes)
        )
    if path == "/clear-notify":
        assert method == "POST" and body.get("id") != []
        for x in notes:
            if "id" not in body or x["id"] in body["id"]:
                x["unread"] = False
        return {}
    if path == "/privacy":
        if method == "PATCH":
            for group, fields in body.items():
                privacy[group].update(fields)
        return deepcopy(privacy)
    if path == "/users/Bob":
        return dict(id=2, username="Bob", nickname="bob")
    if path == "/users/Alice":
        return deepcopy(testuser)
    if path == "/friendlist":
        return dict(friendlist=list(following))
    if path == "/blocklist":
        return dict(blocklist=list(blocked))
    if path in ("/friends/Bob", "/blocklist/Bob"):
        values = blocked if "blocklist" in path else following
        if method == "DELETE":
            values.remove(2)
        elif method == "PUT":
            values.append(2)
        else:
            raise AssertionError(method)
        return {}
    if path.startswith("/wiki/"):
        if method == "PATCH":
            assert body["expectedRevision"] == {"summary": wiki["summary"]}
            wiki.update(
                body[next(x for x in ("subject", "person", "character", "episode") if x in body)]
            )
        return deepcopy(wiki)
    if path == "/groups/demo":
        return dict(id=88, title="demo")
    if path == "/groups/-/topics/20":
        return dict(id=20, title="test", replies=[post])
    if path == "/groups/-/posts/11":
        if method == "PUT":
            post.update(body)
        return deepcopy(post)
    raise AssertionError(path)


def run(*args):
    stream = io.StringIO()
    with patch.object(sys, "argv", ["bangumi.py", *args]), contextlib.redirect_stdout(stream):
        bangumi.main()
    assert key not in stream.getvalue()
    return json.loads(stream.getvalue())


def verified(*args):
    n = len(writes)
    plan = run(*args)
    assert plan["status"] == "preview" and len(writes) == n
    out = run(*args, "--apply", plan["preview"])
    assert out["status"] == "verified" and len(writes) == n + 1, out


def reject(*args):
    prev = len(writes)
    try:
        run(*args)
    except ValueError:
        pass
    else:
        raise AssertionError(args)
    assert len(writes) == prev


for m in (community, p1):
    m.call = call
    m.token = lambda: key
p1.request = lambda req: {
    "scope": '{"read:user":true,"write:wiki":false}',
    "user_id": 1,
    "access_token": key,
    "expires": 1980000000,
}
p1.api = lambda *args, **kwargs: deepcopy(testuser)
assert run("status", "--details")["metadata"]["granted"] == ["read:user"]
reject("mark-read", "--ids", "")
reject("mark-read", "--ids", "0")
reject("mark-read", "--ids", "1,99")
verified("mark-read", "--ids", "1")
assert notes[1]["unread"] and writes[-1][-1] == {"id": [1]}
verified("mark-read", "--all")
assert writes[-1][-1] == {} and run("mark-read", "--all")["status"] == "unchanged"
verified("privacy", "--set", "privateMessage", "--value", "friends")
reject("privacy", "--set", "follow", "--value", "friends")
verified("privacy", "--set", "showNsfwSubject", "--value", "true")
reject("relationship", "block", "Alice")
for op in ("follow", "unfollow", "block", "unblock"):
    verified("relationship", op, "Bob")
assert not following and not blocked
for kind in ("subject", "character", "person", "episode"):
    verified("wiki", kind, "10", "--field", "summary", "--value", "changed" + kind, "--message", "why")
args = ["wiki", "person", "10", "--field", "summary", "--value", "new", "--message", "changed"]
code = run(*args)["preview"]
wiki["summary"] = "concurrent edits"
reject(*args, "--apply", code)
wiki["locked"] = True
reject(*args)
assert (
    run("post", "group", "demo", "--title", "Title", "--content", "Body")["status"] == "manual_required"
)
assert (
    run("reply", "group", "20", "--content", "Reply", "--reply-to", "11")["status"] == "manual_required"
)
assert run("thread", "group", "20")["items"][0]["id"] == 11
reject("reply", "group", "20", "--content", "x", "--reply-to", "123")
post["creatorID"] = 2
reject("edit-post", "group", "11", "--content", "test")
post["creatorID"] = 1
verified("edit-post", "group", "11", "--content", "test")
directory["uid"] = 2
reject("index", "delete", "201")
directory["uid"] = 1
verified("index", "delete", "201")
assert len(writes) == 14
print(
    "PASS 14 simulated mutations, token filtering, ownership, notification IDs, wiki conflicts, draft-only posting"
)
