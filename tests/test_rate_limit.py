"""Offline provider backoff, including an independent CLI worker."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError

from acg_hunter import api
from acg_hunter.core import credentials
from acg_hunter.core import rate_limit as limits
from acg_hunter.providers import moegirl
from acg_hunter.providers.bangumi import bangumi
from acg_hunter.research import google_search
from acg_hunter.video.video import discover


def failure(code=429, delay="45"):
    headers = {} if delay is None else {"Retry-After": delay}
    return HTTPError("https://example.org/private?secret=test", code, "private", headers, None)


class RateLimit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, ACGH_HOME=tmp.name, ACGH_VAULT="0")
        env.start()
        self.addCleanup(env.stop)
        for name in (
            *credentials.ENV.values(),
            "ACGH_CONFIG",
            "ACGH_PROXY",
            "GOOGLE_CSE_API_KEY",
            "GOOGLE_CSE_ID",
        ):
            os.environ.pop(name, None)

    def test_parse(self):
        self.assertEqual(limits.delay(" 3 ", 1000), 3)
        self.assertEqual(limits.delay(formatdate(1010, usegmt=True), 1000.4), 10)
        self.assertEqual(limits.delay(formatdate(999, usegmt=True), 1000), 0)
        for value in (None, "", "34.5", "-1", "1" * 5000, "garbage"):
            self.assertIsNone(limits.delay(value, 1000))

    def test_expiry_and_independent_hosts(self):
        with patch.object(limits, "time", return_value=1000) as clock:
            with self.assertRaises(limits.Limited) as hit, limits.guard("https://a.org/path"):
                raise failure(delay=None)
            self.assertFalse(hit.exception.details["cooldown"])
            clock.return_value += 12
            with self.assertRaises(limits.Limited) as blocked, limits.guard("https://a.org/other"):
                self.fail("A second network call escaped")
            self.assertEqual(blocked.exception.details["retry_after_seconds"], 48)
            with limits.guard("https://b.org"):
                pass
            clock.return_value += 48
            with limits.guard("https://a.org"):
                pass
        self.assertNotIn(b"private", (self.home / "search-limits.sqlite3").read_bytes())

    def test_503_and_normal_http_errors(self):
        for code, delay in [(403, "20"), (503, None), (500, "10")]:
            exc = failure(code, delay)
            with self.assertRaises(HTTPError) as caught, limits.guard("https://example.org"):
                raise exc
            self.assertIs(caught.exception, exc)
        self.assertFalse(list(self.home.iterdir()))
        with self.assertRaises(limits.Limited) as hit, limits.guard("https://example.org"):
            raise failure(503, "12")
        self.assertEqual(hit.exception.details["status"], "temporarily_unavailable")

    def test_longest_cooldown_wins(self):
        with patch.object(limits, "time", return_value=1000):
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda t: limits._state("a.org", (1000 + t, 429)), [1, 60, 15, 45]))
            with self.assertRaises(limits.Limited) as hit, limits.guard("https://a.org"):
                self.fail("Backoff shortened")
            self.assertEqual(hit.exception.details["retry_after_seconds"], 60)

    def test_no_replay_or_paid_fallback(self):
        with (
            patch.object(credentials, "read", return_value="test-only"),
            patch.object(google_search, "build_opener") as opener,
            patch.object(google_search, "fetch", side_effect=AssertionError),
            patch.object(bangumi, "search", return_value={"items": []}),
            patch.object(moegirl, "search", return_value={"items": []}),
            patch("acg_hunter.research.lookup.wiki.search", return_value={"results": []}),
            patch("acg_hunter.research.lookup.baike.search", return_value={"items": []}),
        ):
            send = opener.return_value.open
            send.side_effect = failure()
            result = api.search("fixture")
            self.assertEqual(result["status"], "error")
            self.assertEqual(result["sources"]["official"], "rate_limited")
            self.assertEqual(result["next"], "check_source_error")
            self.assertNotIn("google", result["sources"])
            self.assertGreater(result["retry_after_seconds"]["official"], 0)
            self.assertNotIn("private", json.dumps(result))
            again = google_search.google("different")
            self.assertTrue(again["cooldown"])
            video = discover(SimpleNamespace(query="fixture", site="all", lang="zh", limit=1))
            self.assertEqual(list(video["providers"].values()).count("skipped"), 2)
            send.assert_called_once()

    def test_other_providers_survive(self):
        with (
            patch.object(moegirl, "build_opener") as opener,
            patch.object(
                bangumi,
                "search",
                return_value={"items": [{"name": "fixture", "url": "https://bgm.tv/subject/42"}]},
            ),
        ):
            opener.return_value.open.side_effect = failure()
            result = api.search("fixture", stage="primary")
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["sources"]["moegirl"], "rate_limited")
            self.assertEqual(result["items"][0]["source"], "bangumi")

    def test_fallback_when_storage_unavailable(self):
        (self.home / "search-limits.sqlite3").mkdir()
        with self.assertRaises(limits.Limited), limits.guard("https://example.org"):
            raise failure()
        with self.assertRaises(limits.Limited), limits.guard("https://example.org"):
            self.fail("Missing in-process backoff")

    def test_fresh_worker_reads_cooldown_without_network(self):
        with self.assertRaises(limits.Limited), limits.guard(moegirl.BASE):
            raise failure()
        root = Path(__file__).resolve().parents[1]
        script = """
import sys
sys.path.insert(0, "scripts")
import acceptance
from acg_hunter.providers import moegirl
from unittest.mock import patch
with patch.object(moegirl, "build_opener") as mock:
    mock.return_value.open.side_effect = AssertionError("outbound")
    print(acceptance.json.dumps(acceptance.probe("moegirl")))
    mock.return_value.open.assert_not_called()
"""
        r = subprocess.run(
            [sys.executable, "-I", "-B", "-c", script],
            cwd=root,
            timeout=15,
            capture_output=True,
            check=True,
        )
        result = json.loads(r.stdout)
        self.assertTrue(result["cooldown"])
        self.assertEqual(result["http"], 429)
        self.assertGreater(result["retry_after_seconds"], 0)
