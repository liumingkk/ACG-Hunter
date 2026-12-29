"""Persistent user-run queue for authorized, stable HTTPS book URLs."""

import argparse
import os
import re
import sqlite3
import threading
from contextlib import closing, contextmanager
from urllib.parse import urlsplit

from ..core.config import data_dir
from . import transfer


class Pause(Exception):
    """Requested between chunks."""


@contextmanager
def exclusive(job):
    # Released by the OS even on an interrupted process.
    with (data_dir() / f"job-{job}.lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Task is already running") from exc
        yield


def dispatch(args):
    parser = argparse.ArgumentParser(prog="acgh download")
    sub = parser.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="Queue a stable public HTTPS book URL. No signed query strings.")
    add.add_argument("url")
    add.add_argument("--dest", required=True)
    add.add_argument("--name", required=True)
    add.add_argument("--sha256")
    sub.add_parser("list")
    for op in ("pause", "cancel", "resume", "run"):
        p = sub.add_parser(op)
        p.add_argument("id", type=int)
        if op in ("resume", "run"):
            p.add_argument("--authorized", action="store_true", required=True)
    opt = parser.parse_args(args)
    data_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(
        sqlite3.connect(data_dir() / "downloads.sqlite3", isolation_level=None, check_same_thread=False)
    ) as db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            id INTEGER PRIMARY KEY, state TEXT NOT NULL, url TEXT NOT NULL, dest TEXT NOT NULL,
            name TEXT NOT NULL, expected TEXT, sha256 TEXT, bytes INTEGER)""")
        if opt.cmd == "list":
            return dict(
                status="ok",
                items=[
                    dict(r)
                    for r in db.execute("SELECT id,state,name,bytes,sha256 FROM jobs ORDER BY id DESC")
                ],
            )
        if opt.cmd == "add":
            p = urlsplit(opt.url)
            if (
                p.scheme != "https"
                or not p.hostname
                or p.username is not None
                or p.query
                or p.fragment
                or p.port not in (443, None)
            ):
                raise ValueError("Only stable HTTPS URLs without credentials, queries or fragments")
            if opt.sha256 and not re.fullmatch("[0-9a-fA-F]{64}", opt.sha256):
                raise ValueError("Invalid SHA-256")
            target = transfer.paths(opt.dest, opt.name)
            cursor = db.execute(
                "INSERT INTO jobs(state,url,dest,name,expected) VALUES ('queued',?,?,?,?)",
                (opt.url, str(target.parent), target.name, opt.sha256),
            )
            return dict(status="queued", id=cursor.lastrowid, path=str(target))
        if opt.cmd in ("pause", "cancel"):
            state = "paused" if opt.cmd == "pause" else "cancelled"
            if not db.execute(
                "UPDATE jobs SET state=? WHERE id=? AND state IN ('queued','running','paused','failed')",
                (state, opt.id),
            ).rowcount:
                raise ValueError("Unknown task or already closed")
            return dict(status="requested", target=state, id=opt.id)
        with exclusive(opt.id):
            row = db.execute("SELECT * FROM jobs WHERE id=?", (opt.id,)).fetchone()
            if (
                not row
                or row["state"] in ("saved", "cancelled")
                or (opt.cmd == "run" and row["state"] != "queued")
            ):
                raise ValueError("Task not runnable. Use resume for interrupted jobs")
            target = transfer.paths(row["dest"], row["name"])
            if not db.execute(
                "UPDATE jobs SET state='running' WHERE id=? AND state=?", (opt.id, row["state"])
            ).rowcount:
                raise ValueError("Task changed")

            # Workers share this connection. Serialize the whole cursor operation.
            state_lock = threading.Lock()

            def check():
                with state_lock:
                    current = db.execute("SELECT state FROM jobs WHERE id=?", (opt.id,)).fetchone()
                if current is None or current["state"] != "running":
                    raise Pause()

            @contextmanager
            def finalize(result):
                # Workers have joined. Keep pause/cancel ordered with publication
                # and roll back the state change if the filesystem operation fails.
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    updated = db.execute(
                        "UPDATE jobs SET state='saved',bytes=?,sha256=? WHERE id=? AND state='running'",
                        (result["bytes"], result["sha256"], opt.id),
                    )
                    if not updated.rowcount:
                        raise Pause()
                    yield

            try:
                result = transfer.direct(
                    row["url"], target, 3, row["expected"], True, check=check, finalize=finalize
                )
            except Pause:
                return dict(status="stopped", id=opt.id)
            except BaseException:
                db.execute("UPDATE jobs SET state='failed' WHERE id=? AND state='running'", (opt.id,))
                raise
            return dict(result, id=opt.id)
