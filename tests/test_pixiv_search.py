"""Public Pixiv switches never rely on a login or on server filtering alone."""

import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from acg_hunter import api
from acg_hunter.providers.pixiv import pixiv, works


def response(kind):
    base = dict(title="fixture", illustType=int(kind == "manga"), xRestrict=0)
    rows = [
        dict(base, id="1", aiType=2),
        dict(base, id="2", aiType="2"),
        dict(base, id="3", aiType=1),
        dict(base, id="4"),
        dict(base, id="5", isMasked=True),
        dict(base, id="6", xRestrict=1),
    ]
    return {kind: dict(data=rows, total=100, lastPage=3)}


class PixivSearch(unittest.TestCase):
    def test_modes(self):
        for kind, endpoint in works.TYPES.items():
            for flags, exclude in [
                ([], False),
                (["--include-ai"], False),
                (["--exclude-ai"], True),
                (["--no-ai"], True),
            ]:
                with (
                    self.subTest(kind=kind, flags=flags),
                    patch.object(pixiv, "credential", side_effect=AssertionError),
                    patch.object(pixiv.Client, "request", return_value=response(kind)) as request,
                ):
                    result = pixiv.run(pixiv.parse(["search", kind, "demo", *flags]))
                    request.assert_called_once()
                    path, params = request.call_args.args
                    self.assertEqual(path, "/ajax/search/" + endpoint + "/demo")
                    self.assertEqual(params["mode"], "safe")
                    if exclude:
                        self.assertEqual(params["ai_type"], 1)
                    else:
                        self.assertNotIn("ai_type", params)
                    self.assertEqual(result["ai_filter"], "exclude" if exclude else "include")
                    self.assertEqual(
                        [i["id"] for i in result["items"]],
                        ["3", "4"] if exclude else ["1", "2", "3", "4"],
                    )
                    self.assertEqual(result["next_page"], 2)

    def test_api_and_empty_page(self):
        with patch.object(pixiv.Client, "request", return_value=response("illust")):
            self.assertTrue(api.pixiv_search("demo", limit=1)["items"][0]["ai_generated"])
            result = api.pixiv_search("demo", limit=1, no_ai=True)
            self.assertEqual(result["items"][0]["id"], "3")
            with self.assertRaises(ValueError):
                api.pixiv_search("demo", no_ai="false")
            empty = pixiv.run(
                pixiv.parse(["search", "illust", "demo", "--exclude-ai", "--tag", "missing"])
            )
            self.assertEqual(empty["status"], "empty_page")
            self.assertEqual(empty["ai_filter"], "exclude")

    def test_conflicting_flags(self):
        for flag in ("--exclude-ai", "--no-ai"):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                pixiv.parse(["search", "novel", "demo", flag, "--include-ai"])
