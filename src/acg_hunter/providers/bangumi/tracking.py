"""Personal Bangumi anime tracking. Only explicit, previewed mutations can write."""

import json
import re
from hashlib import sha256
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from acg_hunter import USER_AGENT
from acg_hunter.providers.bangumi.bangumi import API, STATES, NoRedirect, api, link, pick
from acg_hunter.providers.bangumi.bangumi_auth import token

LABELS = {1: "想看", 2: "看过", 3: "在看", 4: "搁置", 5: "抛弃"}
EP_STATES = {"clear": 0, "wish": 1, "done": 2, "dropped": 3}
EP_LABELS = {0: "未标记", 1: "想看", 2: "看过", 3: "抛弃"}


def options(cmds):
    profile = cmds.add_parser("profile", help="查本人或公开档案")
    owner = profile.add_mutually_exclusive_group(required=True)
    owner.add_argument("--mine", action="store_true")
    owner.add_argument("--username")
    profile.add_argument("--stats", action="store_true", help="分五种状态统计动画收藏")
    actions = {"profile": run}
    for name, desc in [
        ("progress", "本人正片进度与漏看集数"),
        ("add", "新增动画收藏"),
        ("state", "调整已有收藏状态"),
        ("mark", "标记或取消逐集进度"),
        ("remove", "返回取消收藏入口和当前状态，不写入"),
    ]:
        p = cmds.add_parser(name, help=desc)
        actions[name] = run
        p.add_argument("id", type=int, help="动画条目 ID")
        if name in ("add", "state"):
            p.add_argument("--state", required=True, choices=STATES)
        if name == "add":
            p.add_argument("--visibility", choices=("private", "public"), default="private")
        if name == "mark":
            group = p.add_mutually_exclusive_group(required=True)
            group.add_argument("--episodes", help="本季正片序号，如 1-5,8")
            group.add_argument("--through", type=int, help="从正片第 1 集看到第 N 集，保留后续标记")
            group.add_argument("--episode-id", type=int, help="本作品单集 ID，可指定特别篇")
            p.add_argument("--state", choices=EP_STATES, default="done")
        if name in ("add", "state", "mark"):
            p.add_argument("--apply", metavar="PREVIEW", help="应用最近一次相同预览的确认码")
    return actions


def account(key=None, username=None, stats=False):
    if not key and not re.fullmatch(r"[A-Za-z0-9_]+", username or ""):
        raise ValueError("需要个人主页 /user/ 后的用户名")
    user = api("/v0/me" if key else "/v0/users/" + username, token=key)
    name = user["username"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", name) or type(user["id"]) is not int or user["id"] <= 0:
        raise ValueError("账号数据异常")
    info = dict(
        pick(user, "id", "username", "nickname", "reg_time"),
        url="https://bgm.tv/user/" + name,
        scope="mine" if key else "public",
    )
    if stats:
        info["anime"] = {
            label: api(
                f"/v0/users/{name}/collections", dict(subject_type=2, type=i, limit=1), token=key
            )["total"]
            for i, label in LABELS.items()
        }
    return info


def collection(user, sid, key):
    try:
        row = api(f"/v0/users/{user}/collections/{sid}", token=key)
    except HTTPError as err:
        if err.code == 404:
            return None
        raise
    if row["subject_id"] != sid or row["subject_type"] != 2 or row["type"] not in LABELS:
        raise ValueError("作品或收藏类型不匹配")
    return dict(state=LABELS[row["type"]], private=row["private"], ep_status=row["ep_status"])


def episodes(sid, key, main=True):
    rows, ids, total = [], set(), None
    while total is None or len(rows) < total:
        params = dict(limit=500, offset=len(rows))
        if main:
            params["episode_type"] = 0
        page = api(f"/v0/users/-/collections/{sid}/episodes", params, token=key)
        if total is None:
            total = page["total"]
        if (
            page["offset"] != len(rows)
            or total != page["total"]
            or not 0 <= total <= 10000
            or not isinstance(page["data"], list)
            or (not page["data"] and len(rows) < total)
        ):
            raise ValueError("章节分页不完整，停止操作")
        for row in page["data"]:
            ep = row["episode"]
            eid = ep["id"]
            if (
                type(eid) is not int
                or eid <= 0
                or eid in ids
                or ep.get("subject_id", sid) != sid
                or (main and ep["type"] != 0)
                or row["type"] not in EP_LABELS
            ):
                raise ValueError("章节归属、类型或 ID 异常")
            ids.add(eid)
            num = (ep.get("ep") or ep["sort"]) if ep["type"] == 0 else None
            rows.append(
                dict(
                    id=eid,
                    number=num,
                    sort=ep["sort"],
                    kind=ep["type"],
                    title=ep.get("name_cn") or ep.get("name"),
                    status=EP_LABELS[row["type"]],
                )
            )
    if len(rows) != total:
        raise ValueError("章节数量不匹配")
    return sorted(rows, key=lambda x: (x["kind"], x["number"] or x["sort"], x["id"]))


def selection(args, rows):
    if args.episode_id is not None:
        matches = [r for r in rows if r["id"] == args.episode_id]
        if len(matches) != 1:
            raise ValueError("单集 ID 不属于此作品")
        return matches
    if args.through is not None and args.state != "done":
        raise ValueError("--through 只用于已看，撤销请精确指定 --episodes")
    spec = f"1-{args.through}" if args.through is not None else args.episodes
    numbers = set()
    for part in spec.split(","):
        if not re.fullmatch(r"[1-9]\d{0,4}(-[1-9]\d{0,4})?", part):
            raise ValueError("请输入正片集数，如 1-5,8")
        pair = [int(v) for v in part.split("-")]
        if pair[0] > pair[-1] or pair[-1] - pair[0] >= 10000:
            raise ValueError("集数范围异常")
        numbers.update(range(pair[0], pair[-1] + 1))
    found = [r for r in rows if r["number"] in numbers and r["kind"] == 0]
    if len(found) != len(numbers) or {r["number"] for r in found} != numbers:
        raise ValueError("指定集数缺失或不唯一，请查 progress 后按单集 ID 操作")
    return found


def send(sid, key, method, payload, by_episode):
    url = f"{API}/v0/users/-/collections/{sid}" + ("/episodes" if by_episode else "")
    req = Request(
        url,
        method=method,
        data=json.dumps(payload).encode(),
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
        },
    )
    with build_opener(NoRedirect).open(req, timeout=18) as response:
        if response.status != 204 and not (method == "POST" and response.status == 202):
            raise ValueError("未收到预期的写入响应")


def preview(result, apply):
    code = sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()[:16]
    if apply is None:
        return dict(result, status="preview", preview=code)
    if apply != code:
        raise ValueError("账号、目标或现有记录与预览不符，未提交，请重新预览")
    return None


def run(args):
    if args.cmd == "profile":
        return account(token() if args.mine else None, args.username, args.stats)
    key = token()
    me = account(key)
    sid = args.id
    subject = api(f"/v0/subjects/{sid}", token=key)
    if subject["id"] != sid or subject["type"] != 2:
        raise ValueError("仅支持匹配的动画条目")

    def read():
        return collection(me["username"], sid, key)

    before = read()
    result = dict(
        account=me["id"],
        subject=pick(subject, "id", "name", "name_cn", "date", "eps", "platform"),
        url=link("subject", sid),
        before=before,
        action=args.cmd,
    )
    if args.cmd == "remove":
        return dict(
            result,
            status="manual_required" if before else "not_found",
            note="公开 API 不支持彻底删除。请在条目页的收藏编辑中取消收藏后复查。"
            if before
            else "当前账号未查到该收藏。未发送任何删除请求。",
        )
    if args.cmd == "add" and before:
        return dict(result, status="already_collected", note="未覆盖已有收藏。如需改状态请使用 state。")
    if args.cmd != "add" and not before:
        return dict(result, status="not_found", note="未读到本人收藏，未修改。请先核对账号与作品。")
    if args.cmd == "progress":
        rows = episodes(sid, key)
        watched = [r["number"] for r in rows if r["status"] == "看过"]
        pending = [r["number"] for r in rows if r["status"] != "看过"]
        return dict(
            result,
            status="read",
            main_count=len(rows),
            watched_count=len(watched),
            gaps=[n for n in pending if watched and n < max(watched)],
            next_unwatched=pending[0] if pending else None,
            episodes=rows,
        )
    by_episode = args.cmd == "mark"
    if by_episode:
        main = args.episode_id is None
        selected = selection(args, episodes(sid, key, main))
        target = EP_LABELS[EP_STATES[args.state]]
        changes = [row for row in selected if row["status"] != target]
        if len(changes) > 100:
            raise ValueError("一次最多修改 100 集，请拆分后核对")
        if not changes:
            return dict(result, status="unchanged")
        payload = dict(type=EP_STATES[args.state], episode_id=[r["id"] for r in changes])
        result.update(changes=changes, target=target)
    else:
        payload = dict(type=STATES[args.state])
        result.update(target=LABELS[payload["type"]])
        if args.cmd == "add":
            payload["private"] = args.visibility == "private"
            result.update(private=payload["private"])
        elif before["state"] == result["target"]:
            return dict(result, status="unchanged")
    plan = preview(result, args.apply)
    if plan:
        return plan
    try:
        send(sid, key, "POST" if args.cmd == "add" else "PATCH", payload, by_episode)
        after = read()
        result.update(after=after)
        if by_episode:
            check = {r["id"]: r["status"] for r in episodes(sid, key, main)}
            ok = after and all(check.get(r["id"]) == target for r in selected)
        else:
            ok = after and after["state"] == result["target"]
        if ok and after["private"] == (before["private"] if before else payload["private"]):
            return dict(result, status="verified")
    except (HTTPException, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        if isinstance(exc, HTTPError):
            result.update(http=exc.code, retry_after=exc.headers.get("Retry-After"))
    return dict(result, status="unverified", note="提交或回读未能核实。先重新查询，禁止自动重复提交。")
