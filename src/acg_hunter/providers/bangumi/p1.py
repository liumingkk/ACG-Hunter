"""Authenticated, redirect-free Bangumi Next client. Never log tokens or raw errors."""

import json
import re
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from acg_hunter import USER_AGENT
from acg_hunter.providers.bangumi.bangumi import NoRedirect, api
from acg_hunter.providers.bangumi.bangumi_auth import token
from acg_hunter.providers.bangumi.tracking import preview

BASE = "https://next.bgm.tv/p1"
UA = USER_AGENT
ERRORS = (OSError, ValueError, KeyError, AttributeError, TypeError, HTTPException)
SCOPES = ("collection", "indices", "topic", "wiki", "relationship", "notify", "user")


def request(req):
    with build_opener(NoRedirect).open(req, timeout=16) as r:
        raw = r.read(8000001)
        if r.status == 204:
            return {}
        if r.status != 200 or len(raw) > 8000000 or r.headers.get_content_type() != "application/json":
            raise ValueError("Bangumi 响应异常")
        data = json.loads(raw)
        if not isinstance(data, dict) or "error" in data:
            raise ValueError("未取得有效的 Bangumi 数据")
        return data


def call(key, path, method="GET", body=None, **params):
    if not re.fullmatch(r"/[a-zA-Z0-9_/-]+", path) or "//" in path:
        raise ValueError("无效的接口路径")
    url = BASE + path + ("?" + urlencode(params) if params else "")
    headers = {"Authorization": "Bearer " + key, "User-Agent": UA, "Accept": "application/json"}
    payload = None
    if body is not None:
        payload = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    return request(Request(url, data=payload, method=method, headers=headers))


def me(key):
    d = call(key, "/me")
    if type(d.get("id")) is not int or d["id"] <= 0 or not re.fullmatch("[a-zA-Z0-9_]+", d["username"]):
        raise ValueError("无法确认当前用户")
    return {k: d[k] for k in ("id", "username", "nickname")}


def failure(exc):
    if isinstance(exc, HTTPError):
        return {"http": exc.code, "retry_after": exc.headers.get("Retry-After")}
    return {"reason": type(exc).__name__}


def auth_metadata(key, uid):
    # The status endpoint can echo the bearer. Only export known scopes and the expiry.
    req = Request(
        "https://bgm.tv/oauth/token_status",
        data=urlencode({"access_token": key}).encode(),
        headers={"User-Agent": UA, "Accept": "application/json"},
    )
    data = request(req)
    if str(data.get("user_id")) != str(uid):
        raise ValueError("令牌元数据无法与本人对应")
    scope = data.get("scope")
    if isinstance(scope, str):
        scope = json.loads(scope) if scope.startswith(("{", "[")) else scope.split()
    if isinstance(scope, dict):
        scope = [k for k, v in scope.items() if v is True]
    allowed = [rw + ":" + name for name in SCOPES for rw in ("read", "write")]
    expires = int(data.get("expires") or 0)
    return dict(
        expires_at=datetime.fromtimestamp(expires, timezone.utc).isoformat() if expires > 0 else None,
        granted=[x for x in allowed if x in scope] if isinstance(scope, list) else None,
    )


def status(args):
    key = token()
    user = me(key)
    if api("/v0/me", token=key)["id"] != user["id"]:
        raise ValueError("两套接口账号不一致，停止操作")
    result = dict(status="authenticated", account=user, write_tested=False)
    if args.details:
        try:
            result["metadata"] = auth_metadata(key, user["id"])
        except ERRORS + (OverflowError,) as exc:
            result["metadata"] = failure(exc)
    if args.check:
        checks = {
            "collection": ("/collections/subjects", {"limit": 1}, "data"),
            "indices": ("/users/" + user["username"] + "/indexes", {"limit": 1}, "data"),
            "topic": ("/subjects/400602/topics", {"limit": 1}, "data"),
            "wiki": ("/wiki/subjects/400602", {}, "id"),
            "relationship": ("/blocklist", {}, "blocklist"),
            "notify": ("/notify", {"limit": 1, "unread": "true"}, "data"),
            "user": ("/privacy", {}, "settings"),
        }
        result["reads"] = {}
        for name, (path, params, field) in checks.items():
            try:
                data = call(key, path, **params)
                result["reads"][name] = "ok" if field in data else "unexpected"
            except ERRORS as exc:
                result["reads"][name] = failure(exc)
                if getattr(exc, "code", None) in (401, 429):
                    break
    return result


def change(args, key, user, action, path, method, payload, before, check, **details):
    plan = dict(
        account=user["id"],
        action=action,
        path=path,
        method=method,
        before=before,
        changes=payload,
        **details,
    )
    pending = preview(plan, args.apply)
    if pending:
        return pending
    try:
        response = call(key, path, method, payload)
        if check(response):
            return dict(plan, status="verified")
    except ERRORS as exc:
        plan.update(failure(exc))
    return dict(plan, status="unverified", note="提交或回读未核实，请先查当前状态，不自动重发。")


def delete_index(args):
    key = token()
    user = me(key)
    iid = args.index_id
    path = f"/indexes/{iid}"
    data = call(key, path)
    if data["id"] != iid or user["id"] != data["uid"]:
        raise ValueError("只能删除本人创建的目录")

    def check(_):
        try:
            call(key, path)
        except HTTPError as exc:
            if exc.code == 404:
                return me(key)["id"] == user["id"]
            raise
        return False

    before = {k: data.get(k) for k in ("id", "uid", "title", "desc", "private", "total", "updatedAt")}
    return change(
        args,
        key,
        user,
        "delete_index",
        path,
        "DELETE",
        None,
        before,
        check,
        url=f"https://bgm.tv/index/{iid}",
        warning="删除整份目录及全部收录关系。请确认目录 ID、标题和范围。",
    )
