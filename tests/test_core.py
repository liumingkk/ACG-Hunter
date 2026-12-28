import hashlib
import io
import os
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from acg_hunter import api
from acg_hunter.core import credentials
from acg_hunter.core.config import configure_network, settings
from acg_hunter.downloaders import queue, transfer
from acg_hunter.normalization.characters import resolve
from acg_hunter.video.acg import classify


class Cases(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        env = patch.dict(
            os.environ, ACGH_HOME=d.name, ACGH_VAULT="0", ACGH_CONFIG=str(self.root / "config.toml")
        )
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("ACGH_PROXY", None)

    def test_settings(self):
        path = self.root / "config.toml"
        path.write_text('limit=4\nproxy="direct"')
        self.assertEqual(settings().limit, 4)
        configure_network(settings())
        self.assertEqual(os.environ.get("no_proxy"), "*")
        for invalid in ('proxy="http://me:password@localhost:1234"', 'key="not allowed"', "limit=0"):
            path.write_text(invalid)
            with self.assertRaises(ValueError):
                settings()

    def test_credentials(self):
        with (
            patch.dict(os.environ, PIXIV_PHPSESSID="dummy"),
            patch.object(credentials, "vault", side_effect=AssertionError()),
        ):
            self.assertIsNone(credentials.saved("Bangumi"))
            self.assertEqual(credentials.read("Pixiv"), "dummy")

    def test_roles(self):
        self.assertEqual(resolve("雷姆"), resolve("蕾姆"))
        self.assertEqual(resolve("艾米莉亚")[0]["id"], 35608)
        self.assertEqual(resolve("胡蝶忍"), resolve("蝴蝶忍"))
        self.assertEqual(resolve("未知词"), [])
        self.assertEqual(classify(dict(title="游戏开发"))["label"], "acg")
        self.assertEqual(classify(dict(title="财经"))["label"], "excluded")
        self.assertEqual(classify(dict(title="鱿鱼游戏"))["label"], "review")

    def test_normalized(self):
        data = dict(
            bangumi={
                "status": "candidates",
                "items": [dict(id=33, name_cn="示例", url="https://bgm.tv/subject/33")],
            },
            moegirl={"status": "error", "reason": "not for clients"},
            wikipedia={
                "status": "ok",
                "results": [
                    dict(title="A", url="https://bgm.tv/subject/33#id"),
                    dict(url="javascript:void(0)"),
                ],
            },
            checked_at="today",
            next="verify_candidates",
        )
        with patch.object(api, "lookup", return_value=data):
            result = api.search("示例")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(len(result["items"]), 1)
        self.assertNotIn("not for clients", str(result))
        with self.assertRaises(ValueError):
            api.search("", limit=0)

    def test_queue(self):
        args = ["add", "https://example.org/t.pdf", "--name", "t.pdf", "--dest", str(self.root)]
        with self.assertRaises(ValueError):
            queue.dispatch(["add", args[1] + "?signature=dummy", *args[2:]])
        key = str(queue.dispatch(args)["id"])
        queue.dispatch(["pause", key])
        self.assertEqual(queue.dispatch(["list"])["items"][0]["state"], "paused")
        blob = b"%PDF-1.7\nsample\n%%EOF"

        class Response(io.BytesIO):
            status = 200
            headers = Message()

        Response.headers["Content-Type"] = "application/pdf"
        Response.headers["Content-Length"] = str(len(blob))
        with patch.object(transfer, "open_url", side_effect=lambda *a: Response(blob)):
            saved = queue.dispatch(["resume", key, "--authorized"])
        self.assertEqual(saved["sha256"], hashlib.sha256(blob).hexdigest())
        self.assertEqual((self.root / "t.pdf").read_bytes(), blob)
        self.assertEqual(queue.dispatch(["list"])["items"][0]["state"], "saved")
        with self.assertRaises(ValueError):
            queue.dispatch(["resume", key, "--authorized"])
