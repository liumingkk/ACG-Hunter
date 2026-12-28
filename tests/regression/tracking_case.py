import contextlib
import io
import json
import sys
from copy import deepcopy
from unittest.mock import patch
from urllib.error import HTTPError

from acg_hunter.providers.bangumi import bangumi as b
from acg_hunter.providers.bangumi import bangumi_auth as auth
from acg_hunter.providers.bangumi import indices as i
from acg_hunter.providers.bangumi import tracking as t


class Response:
    def __init__(self, data=None, status=200):
        self.status = status
        self.body = json.dumps(data).encode() if data is not None else b""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return self.body


writes = []
directory = dict(id=11, title="Test", desc="retain", creator={"username": "alice"})
sub = dict(id=21, type=2, name="test", eps=12)
personal = None
eps = [
    dict(episode=dict(id=100 + n, type=0, sort=12 + n, ep=n), type=2 if n in (1, 3) else 0)
    for n in range(1, 13)
]
items = []
key = "FAKE-TEST"


def get(path, params=None, token=None):
    assert token == key
    if path == "/v0/me":
        return dict(id=1, username="alice", nickname="test", email="NOT_OUTPUT")
    if path == "/v0/subjects/21":
        return sub
    if path == "/v0/users/alice/collections/21":
        if not personal:
            raise HTTPError("test", 404, "", {}, None)
        return personal
    if path == "/v0/users/-/collections/21/episodes":
        assert params["episode_type"] == 0
        return dict(data=deepcopy(eps), total=12, offset=0)
    if path == "/v0/indices/11":
        return deepcopy(directory)
    if path == "/v0/indices/11/subjects":
        return dict(total=len(items), data=deepcopy(items), offset=0)
    raise AssertionError(path)


class Mock:
    def open(self, req, timeout):
        global personal
        path = req.full_url.removeprefix("https://api.bgm.tv")
        method = req.get_method()
        assert req.get_header("Authorization") == "Bearer " + key
        body = json.loads(req.data) if req.data else {}
        writes.append((method, path, body))
        if path == "/v0/users/-/collections/21":
            if method == "POST":
                assert body == dict(type=3, private=True)
                personal = dict(subject_id=21, subject_type=2, ep_status=2, **body)
                return Response(status=202)
            assert method == "PATCH" and list(body) == ["type"]
            personal.update(body)
            return Response(status=204)
        if path == "/v0/users/-/collections/21/episodes":
            assert method == "PATCH"
            for row in eps:
                if row["episode"]["id"] in body["episode_id"]:
                    row["type"] = body["type"]
            personal["ep_status"] = sum(r["type"] == 2 for r in eps)
            return Response(status=204)
        if path == "/v0/indices" or path == "/v0/indices/11":
            assert method == ("POST" if path == "/v0/indices" else "PUT")
            directory.update(title=body["title"], desc=body["description"])
            return Response(directory if method == "POST" else None)
        if path == "/v0/indices/11/subjects":
            assert method == "POST" and body["subject_id"] == 21
            items.append(dict(sub, comment=body["comment"]))
            return Response(items[0])
        if path == "/v0/indices/11/subjects/21":
            if method == "DELETE":
                items.clear()
            else:
                assert method == "PUT"
                items[0]["comment"] = body["comment"]
            return Response()
        if path == "/v0/indices/11/collect":
            assert method in ("POST", "DELETE")
            return Response()
        raise AssertionError(path)


def run(*args):
    stream = io.StringIO()
    with patch.object(sys, "argv", ["bangumi.py", *args]), contextlib.redirect_stdout(stream):
        b.main()
    assert key not in stream.getvalue() and "NOT_OUTPUT" not in stream.getvalue()
    return json.loads(stream.getvalue())


def commit(*args, expect="verified"):
    n = len(writes)
    plan = run(*args)
    assert plan["status"] == "preview" and len(writes) == n
    out = run(*args, "--apply", plan["preview"])
    assert out["status"] == expect and len(writes) == n + 1, out
    return out


def rejected(*args):
    prev = len(writes)
    try:
        run(*args)
    except ValueError:
        pass
    else:
        raise AssertionError(args)
    assert len(writes) == prev


for module in (b, i, t):
    module.api = get
    module.build_opener = lambda *a: Mock()
for module in (t, i, auth):
    module.token = lambda: key
assert run("profile", "--mine")["username"] == "alice"
commit("add", "21", "--state", "doing")
assert run("add", "21", "--state", "done")["status"] == "already_collected"
assert run("progress", "21")["gaps"] == [2]
commit("mark", "21", "--episodes", "6")
assert writes[-1][2]["episode_id"] == [106]
commit("mark", "21", "--through", "8")
assert writes[-1][2]["episode_id"] == [102, 104, 105, 107, 108]
commit("mark", "21", "--episodes", "6,8", "--state", "clear")
assert writes[-1][2] == dict(type=0, episode_id=[106, 108])
assert run("mark", "21", "--episodes", "1")["status"] == "unchanged"
rejected("mark", "21", "--episodes", "15")
rejected("state", "21", "--state", "done", "--apply", "stale")
commit("state", "21", "--state", "hold")
assert run("remove", "21")["status"] == "manual_required"
old = deepcopy(personal)
commit("index", "create", "--title", "sample", "--description", "keep")
commit("index", "edit", "11", "--title", "new")
assert directory["desc"] == "keep"
commit("index", "add", "11", "21", "--comment", "good", "--sort", "1", expect="partially_verified")
assert run("index", "add", "11", "21")["status"] == "already_in_index"
rejected("index", "update", "11", "21", "--comment", "draft")
commit("index", "update", "11", "21", "--sort", "2", expect="partially_verified")
assert writes[-1][-1] == {"sort": 2, "comment": "good"}
commit("index", "remove", "11", "21")
assert run("index", "update", "11", "21", "--sort", "3")["status"] == "not_found"

assert old == personal
directory["creator"]["username"] = "other"
rejected("index", "edit", "11", "--title", "no")
rejected("index", "remove", "11", "21")
commit("index", "follow", "11", expect="accepted")
commit("index", "unfollow", "11", expect="accepted")
print(
    "PASS: profile, preview, state, per-episode changes, gaps, directory & entries, ownership, follows, manual limits;",
    len(writes),
    "mock writes",
)
