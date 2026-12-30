"""Remember provider backoff across public searches. Never replay a request."""

import math
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import timezone
from email.utils import parsedate_to_datetime
from time import time
from urllib.error import HTTPError
from urllib.parse import urlsplit

from .config import data_dir

DEFAULT_WAIT = 60
_lock = threading.Lock()
_local = {}


def delay(value, now):
    """Parse Retry-After seconds or an HTTP date. Reject malformed or huge inputs."""
    if not isinstance(value, str) or len(value) > 128:
        return None
    value = value.strip()
    if value.isascii() and value.isdecimal():
        return min(int(value), 2**31 - 1)
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0, math.ceil(when.timestamp() - now))
    except (ValueError, TypeError, OverflowError, OSError, IndexError, AttributeError):
        return None


class Limited(HTTPError):
    def __init__(self, code, seconds, cached):
        super().__init__("", code, "Provider cooldown", {"Retry-After": str(seconds)}, None)
        self.details = dict(
            status="rate_limited" if code == 429 else "temporarily_unavailable",
            http=code,
            retry_after_seconds=seconds,
            cooldown=cached,
        )


def http_error(exc):
    if isinstance(exc, Limited):
        return dict(exc.details, retry_after=str(exc.details["retry_after_seconds"]))
    return dict(status="error", http=exc.code, retry_after=(exc.headers or {}).get("Retry-After"))


def _state(host, update=None):
    """Store only a hostname, deadline and code. A shorter response never wins."""
    path = data_dir() / "search-limits.sqlite3"
    key = (path, host)
    with _lock:
        best = max(_local.get(key, (0, 0)), update or (0, 0))
        try:
            if update:
                path.parent.mkdir(parents=True, exist_ok=True)
            if update or path.is_file():
                with closing(sqlite3.connect(path, timeout=0.5)) as db, db:
                    if update:
                        db.execute(
                            "CREATE TABLE IF NOT EXISTS limits (host TEXT PRIMARY KEY, "
                            "deadline REAL NOT NULL, code INTEGER NOT NULL)"
                        )
                        db.execute(
                            "INSERT INTO limits VALUES (?, ?, ?) ON CONFLICT(host) DO UPDATE "
                            "SET deadline=excluded.deadline, code=excluded.code "
                            "WHERE excluded.deadline > limits.deadline",
                            (host, *update),
                        )
                    row = db.execute(
                        "SELECT deadline, code FROM limits WHERE host=?", (host,)
                    ).fetchone()
                    if (
                        row
                        and row[1] in (429, 503)
                        and isinstance(row[0], (int, float))
                        and math.isfinite(row[0])
                    ):
                        best = max(best, row)
        except (sqlite3.Error, OSError):
            # Read-only or busy data directories still get in-process protection.
            pass
        if best[0] > time():
            _local[key] = best
        else:
            _local.pop(key, None)
        return best


@contextmanager
def guard(url):
    """For fixed public provider URLs only. Never hold locks across network I/O."""
    host = urlsplit(url).hostname
    deadline, code = _state(host)
    remaining = math.ceil(deadline - time())
    if remaining > 0:
        raise Limited(code, remaining, True)
    try:
        yield
    except Limited:
        raise
    except HTTPError as exc:
        if exc.code not in (429, 503):
            raise
        now = time()
        seconds = delay((exc.headers or {}).get("Retry-After"), now)
        if seconds is None and exc.code != 429:
            raise
        seconds = DEFAULT_WAIT if seconds is None else max(1, seconds)
        exc.close()
        deadline, _ = _state(host, (now + seconds, exc.code))
        raise Limited(exc.code, max(1, math.ceil(deadline - time())), False) from None
