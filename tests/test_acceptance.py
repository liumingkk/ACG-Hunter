"""Offline contracts for the live acceptance runner."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from acg_hunter.providers import baike, moegirl, wiki
from acg_hunter.providers.bangumi import bangumi
from acg_hunter.research import google_search

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import acceptance as runner  # noqa: E402


class Acceptance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(
            os.environ, ACGH_HOME=tmp.name, ACGH_CONFIG=str(self.root / "config.toml"), ACGH_VAULT="0"
        )
        env.start()
        self.addCleanup(env.stop)
        for key in (
            *runner.credentials.ENV.values(),
            "GOOGLE_CSE_API_KEY",
            "GOOGLE_CSE_ID",
            "ACGH_PROXY",
        ):
            os.environ.pop(key, None)

    def cli(self, *args):
        with (
            redirect_stdout(io.StringIO()) as out,
            patch.object(runner, "revision", return_value="fixture"),
        ):
            code = runner.main(list(args))
        return code, json.loads(out.getvalue())

    def test_plan_no_network_or_credentials(self):
        with (
            patch.object(runner, "run_one", side_effect=AssertionError),
            patch.object(runner.credentials, "read", side_effect=AssertionError),
        ):
            code, data = self.cli()
            self.assertEqual(code, 0)
            self.assertEqual(data["mode"], "plan")
            self.assertEqual([x["name"] for x in data["checks"]], list(runner.PUBLIC))
            self.assertTrue(all(x["access"] == "public" for x in data["checks"]))
            code, data = self.cli("--only", "pixiv-account", "serper")
            self.assertEqual(data["summary"], dict(selected=2, passed=0, failed=0))

    def test_worker_only_inherits_selected_credentials(self):
        keys = {*runner.credentials.ENV.values(), "GOOGLE_CSE_API_KEY", "GOOGLE_CSE_ID"}
        with patch.dict(os.environ, {**dict.fromkeys(keys, "dummy"), "ACGH_VAULT": "1"}):
            for name in runner.CHECKS:
                env = runner.environment(name)
                if name in runner.ACCESS:
                    self.assertEqual(
                        keys.intersection(env), {runner.credentials.ENV[runner.ACCESS[name]]}
                    )
                else:
                    self.assertFalse(keys.intersection(env))
                    self.assertEqual(env["ACGH_VAULT"], "0")

    def test_real_worker_missing_credentials(self):
        # No vault or credentials. The worker must stop before contacting a provider.
        with patch.dict(os.environ, ACGH_VAULT="0"):
            code, data = self.cli("--live", "--only", "serper", "bangumi-account", "pixiv-account")
        self.assertEqual(code, 1)
        self.assertEqual([x["status"] for x in data["checks"]], ["missing_credential"] * 3)

    def test_public_results(self):
        def row(host, title):
            return {"url": f"https://{host}/entry", "title": title}

        with (
            patch.object(
                bangumi,
                "api",
                return_value={
                    "total": 1,
                    "offset": 0,
                    "data": [{"name": runner.JP, "id": 1, "type": 2}],
                },
            ),
            patch.object(
                moegirl, "search", return_value={"items": [row("zh.moegirl.org.cn", runner.ZH)]}
            ),
            patch.object(baike, "search", return_value={"items": [row("baike.baidu.com", runner.ZH)]}),
            patch.object(
                wiki,
                "search",
                side_effect=lambda lang, term, *a: {"results": [row(lang + ".wikipedia.org", term)]},
            ),
            patch.object(
                google_search,
                "google",
                return_value={
                    "status": "ok",
                    "source": "Google Search",
                    "items": [{"url": "https://frieren-anime.jp/", "title": runner.OFFICIAL}],
                },
            ) as google,
        ):
            for case in runner.PUBLIC:
                with self.subTest(case=case):
                    self.assertEqual(runner.probe(case)["status"], "passed")
            google.assert_called_once_with(runner.OFFICIAL, "ja", 10, allow_news=False)

    def test_catalogues_and_opt_in_providers(self):
        from acg_hunter.downloaders import dmhy, sources
        from acg_hunter.providers.pixiv import pixiv_client

        manga = {"url": "https://mangadex.org/title/demo", "title": "Demo", "titles": {"ja": runner.JP}}
        novel = {"url": "https://ncode.syosetu.com/n0000xx/", "title": runner.CHECKS["novel"]}
        topic = {"url": "https://share.dmhy.org/topics/view/123", "title": runner.ZH}
        with (
            patch.object(sources, "manga_search", return_value=[manga]),
            patch.object(sources, "narou", return_value=[novel]),
            patch.object(dmhy, "search", return_value={"items": [topic]}),
            patch.object(runner.credentials, "read", return_value="123_fakekey123"),
            patch.object(
                google_search,
                "organic",
                return_value=[{"title": runner.OFFICIAL, "url": "https://frieren-anime.jp/"}],
            ) as paid,
            patch.object(pixiv_client, "Client") as client,
        ):
            client.return_value.login.return_value.uid = "123"
            for name in ("manga", "novel", "dmhy", "serper", "pixiv-account"):
                with self.subTest(case=name):
                    self.assertEqual(runner.probe(name)["status"], "passed")
            paid.assert_called_once_with(runner.OFFICIAL, "ja", 10, "123_fakekey123")
            client.return_value.login.assert_called_once_with()
            client.return_value.login.return_value.uid = "456"
            self.assertEqual(runner.probe("pixiv-account"), {"status": "invalid_response"})

    def test_pixiv_public_modes(self):
        from acg_hunter.providers.pixiv import pixiv

        row = dict(
            title="Demo",
            tags=[runner.JP],
            kind="manga",
            ai_generated=True,
            url="https://www.pixiv.net/artworks/123",
        )
        page = {"ai_filter": "include", "items": [row]}
        with (
            patch.object(pixiv, "search", return_value=page),
            patch.object(runner.credentials, "read", side_effect=AssertionError),
        ):
            self.assertEqual(
                runner.probe("pixiv-manga-include"), {"status": "passed", "count": 1, "ai_count": 1}
            )
            self.assertEqual(runner.probe("pixiv-manga-exclude")["status"], "invalid_response")
            page["ai_filter"] = "exclude"
            self.assertEqual(runner.probe("pixiv-manga-exclude")["status"], "mismatch")
            row["ai_generated"] = False
            self.assertEqual(runner.probe("pixiv-manga-exclude")["status"], "passed")
            row["url"] = "https://example.org/123"
            self.assertEqual(runner.probe("pixiv-manga-exclude")["status"], "invalid_response")

    def test_false_positives(self):
        for rows, expected in [
            ([], "empty"),
            ([{"title": runner.JP, "url": "https://bgm.tv.example.org/subject/1"}], "invalid_response"),
            ([{"name": runner.JP, "url": "https://someone@bgm.tv/subject/1"}], "invalid_response"),
            ([{"title": "Unrelated", "url": "https://bgm.tv/subject/1"}], "mismatch"),
        ]:
            self.assertEqual(runner.match(rows, {"bgm.tv"}, runner.TITLES)["status"], expected)
        with patch.object(google_search, "google", return_value={"status": "verification_required"}):
            self.assertEqual(runner.probe("google"), {"status": "verification_required"})
        with patch.object(google_search, "google", return_value={"status": "news_only"}):
            self.assertNotEqual(runner.probe("google")["status"], "passed")

    def test_sanitized_errors_and_identity(self):
        private = "private-fixture"
        with patch.object(baike, "search", side_effect=HTTPError(private, 429, private, {}, None)):
            self.assertEqual(runner.probe("baike"), {"status": "http_error", "http": 429})
        with patch.object(moegirl, "search", side_effect=ValueError(private)):
            self.assertEqual(runner.probe("moegirl"), {"status": "invalid_response"})
        with (
            patch.object(runner.credentials, "read", return_value=private),
            patch.object(bangumi, "api", return_value={"id": 42, "username": private}) as api,
        ):
            self.assertEqual(runner.probe("bangumi-account"), {"status": "passed"})
            api.assert_called_once_with("/v0/me", token=private)

    def test_cooldown_report(self):
        with patch.object(
            runner.subprocess,
            "run",
            return_value=subprocess.CompletedProcess(
                [],
                0,
                stdout=b'{"status":"rate_limited","http":429,"retry_after_seconds":40,"cooldown":true,"token":"private"}',
            ),
        ):
            code, report = self.cli("--live", "--only", "serper")
        self.assertEqual(code, 1)
        check = report["checks"][0]
        self.assertEqual(check["status"], "rate_limited")
        self.assertEqual(check["retry_after_seconds"], 40)
        self.assertTrue(check["cooldown"])
        self.assertNotIn("private", str(report))

    def test_timeout_continues_and_report_is_exclusive(self):
        path = self.root / "run.json"
        with patch.object(
            runner.subprocess,
            "run",
            side_effect=[
                subprocess.TimeoutExpired("secret-fixture", 1),
                subprocess.CompletedProcess(
                    [], 0, stdout=b'{"status":"passed","count":1,"token":"secret-fixture"}'
                ),
            ],
        ) as run:
            code, data = self.cli(
                "--live",
                "--only",
                "wiki-ja",
                "baike",
                "wiki-ja",
                "--timeout",
                "1",
                "--report",
                str(path),
            )
            self.assertEqual(code, 1)
            self.assertEqual(data["summary"], dict(selected=2, passed=1, failed=1))
            self.assertEqual(data["checks"][0]["status"], "timeout")
            self.assertEqual(run.call_count, 2)
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                self.cli("--live", "--report", str(path))
            self.assertEqual(run.call_count, 2)
        self.assertEqual(json.loads(path.read_bytes()), data)
        self.assertNotIn(b"secret-fixture", path.read_bytes())
