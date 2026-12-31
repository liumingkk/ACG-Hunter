import os
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from urllib import request
from urllib.error import HTTPError

from acg_hunter import api
from acg_hunter.core import config
from acg_hunter.providers import wiki
from acg_hunter.proxy import vpn_status
from acg_hunter.research import lookup


class SearchPolicy(TestCase):
    def test_workbuddy_inherited_proxy(self):
        old = "http://127.0.0.1:4818"
        new = "http://127.0.0.1:12017"
        with (
            patch.dict(
                os.environ,
                {"https_proxy": old, "http_proxy": old, "no_proxy": "example.org"},
                clear=True,
            ),
            patch.object(
                request, "getproxies_registry", create=True, return_value={"http": new, "https": new}
            ),
            patch.object(vpn_status, "local_status") as status,
        ):
            status.return_value = dict(proxy_http=new, proxy_owned_by_core=False)
            config.workbuddy_proxy()
            self.assertEqual(os.environ["https_proxy"], old)
            status.return_value["proxy_owned_by_core"] = True
            os.environ["http_proxy"] = "http://other.example:8888"
            config.workbuddy_proxy()
            self.assertEqual(os.environ["https_proxy"], old)
            os.environ["http_proxy"] = old
            config.workbuddy_proxy()
            self.assertEqual(os.environ["https_proxy"], new)
            self.assertEqual(os.environ["no_proxy"], "example.org")

    def test_dynamic_workbuddy_port(self):
        new = "http://127.0.0.1:12017"
        old = "http://127.0.0.1:39425"
        with (
            patch.dict(os.environ, {"http_proxy": old, "https_proxy": old}, clear=True),
            patch.object(
                request, "getproxies_registry", create=True, return_value={"http": new, "https": new}
            ) as system,
            patch.object(
                vpn_status, "local_status", return_value=dict(proxy_http=new, proxy_owned_by_core=True)
            ),
        ):
            for other in [
                "http://localhost:39426",
                "socks5://localhost:39425",
                "http://example.org:39425",
                "http://user@localhost:39425",
                "http://localhost:bad",
                "http://localhost:39425/path",
            ]:
                os.environ["https_proxy"] = other
                config.workbuddy_proxy()
                self.assertEqual(os.environ["http_proxy"], old)
                self.assertEqual(os.environ["https_proxy"], other)
            system.assert_not_called()
            os.environ["https_proxy"] = old
            config.workbuddy_proxy()
            self.assertEqual(request.getproxies_environment()["https"], new)
            self.assertEqual(request.getproxies_environment()["http"], new)

    def test_explicit_and_non_workbuddy(self):
        with (
            patch.object(config, "workbuddy_proxy") as hook,
            patch.dict(os.environ, ACGH_PROXY="system"),
        ):
            config.settings(workbuddy=True)
            config.settings()
            hook.assert_not_called()

    def test_first_http_error_stops_entire_search(self):
        with (
            patch.object(
                lookup, "google", return_value={"status": "http_error", "http": 502, "items": []}
            ) as google,
            patch.object(lookup, "pair", side_effect=AssertionError),
            patch.object(lookup.bangumi, "search", side_effect=AssertionError),
        ):
            data = api.search("fixture", fail_fast=True)
            self.assertEqual(data["stopped_at"], "official")
            self.assertEqual(data["status"], "error")
            google.assert_called_once_with("fixture 公式", "ja", 10, allow_news=False)

    def test_partial_and_empty(self):
        with (
            patch.object(lookup.bangumi, "search") as bg,
            patch.object(lookup.moegirl, "search") as moe,
            patch.object(lookup.wiki, "search", side_effect=AssertionError),
        ):
            bg.return_value = {"items": []}
            self.assertEqual(api.search("x", stage="primary", fail_fast=True)["stopped_at"], "bangumi")
            moe.assert_not_called()
            bg.return_value = {"items": [{"name": "x", "url": "https://bgm.tv/subject/1"}]}
            moe.side_effect = HTTPError("https://example.org", 502, "bad gateway", {}, None)
            data = api.search("x", stage="primary", fail_fast=True)
            self.assertEqual(data["stopped_at"], "moegirl")
            self.assertEqual(data["status"], "partial")

    def test_no_keyword_retry(self):
        with patch.object(wiki, "candidates", return_value={"results": []}) as call:
            wiki.search("zh", "雷姆", 1, "character", "作品", fail_fast=True)
            call.assert_called_once()

    def test_anime_page_precedes_manga(self):
        title = "葬送的芙莉蓮"

        def page(i, name):
            return dict(
                ns=0,
                title=name,
                pageid=i,
                lastrevid=i + 10,
                canonicalurl=f"https://zh.wikipedia.org/?curid={i}",
                extract="MADHOUSE" if i == 2 else "漫畫",
            )

        base = page(1, title)
        anime = page(2, title + " (動畫)")
        response = {"query": {"pages": [base, anime, {"ns": 0, "missing": True}]}}
        with (
            patch.object(wiki, "request", return_value=response) as call,
            patch.object(lookup.baike, "search", return_value={"items": []}),
        ):
            data = api.search("葬送的芙莉莲", stage="secondary", media_type="anime")
            call.assert_called_once()
            self.assertIn("葬送的芙莉莲 (動畫)", call.call_args.kwargs["titles"])
            self.assertEqual([x["title"] for x in data["items"]], [anime["title"]])
            args = SimpleNamespace(
                title=title,
                lang="zh",
                page_id=None,
                type="anime",
                toc=False,
                section=None,
                find=None,
                offset=0,
                chars=600,
                revision=12,
            )
            row = wiki.read(args)
            self.assertEqual(row["text"], "MADHOUSE")
            self.assertTrue(row["permalink"].endswith("oldid=12"))
            response["query"]["pages"] = [base]
            data = api.search("葬送的芙莉莲", stage="secondary", media_type="anime", fail_fast=True)
            self.assertEqual(data["stopped_at"], "wikipedia")
            self.assertEqual(data["status"], "partial")
            self.assertIn("warning", data)
            args.revision = None
            self.assertIn("warning", wiki.read(args))
            args.page_id = 1
            self.assertEqual(wiki.read(args)["page_id"], 1)
            self.assertEqual(call.call_args.kwargs["pageids"], 1)
