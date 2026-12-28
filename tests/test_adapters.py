import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from acg_hunter.downloaders import dmhy
from acg_hunter.research import lookup

ROOT = Path(__file__).resolve().parents[1]


class Adapters(TestCase):
    def test_bundle(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(
                [sys.executable, str(ROOT / "scripts/build_workbuddy.py"), "--out", folder], check=True
            )
            with zipfile.ZipFile(next(Path(folder).glob("*.zip"))) as z:
                self.assertIsNone(z.testzip())
                z.extractall(folder)
            root = Path(folder) / "acg-hunter"
            meta = json.loads((root / ".codebuddy-plugin/plugin.json").read_text("utf8"))
            self.assertEqual(len(meta["skills"]), 8)
            for skill in meta["skills"]:
                self.assertTrue((root / skill / "SKILL.md").is_file())
            for path in [
                "scripts/lookup.py",
                "skills/pixiv/scripts/pixiv.py",
                "skills/bangumi-api/scripts/bangumi.py",
                "skills/video-download/scripts/video.py",
            ]:
                subprocess.run(
                    [sys.executable, "-B", "-S", str(root / path), "--help"],
                    cwd=folder,
                    check=True,
                    capture_output=True,
                )

    def test_search_fallback(self):
        args = SimpleNamespace(
            keyword="demo",
            kind="subject",
            stage="auto",
            lang="zh",
            context="",
            official_term=None,
            limit=1,
            wiki_term=None,
            zh_term=None,
            zh_work=None,
            subject_id=None,
            alias=[],
        )
        with (
            patch.object(lookup, "google", return_value=dict(status="ok", items=[])) as google,
            patch.object(lookup.bangumi, "search", return_value={"items": []}),
            patch.object(lookup.moegirl, "search", side_effect=TimeoutError),
            patch.object(lookup.wiki, "search", return_value={"results": []}),
            patch.object(lookup.baike, "search", return_value={"items": []}),
        ):
            r = lookup.lookup(args)
            self.assertEqual(r["next"], "google")
            self.assertEqual(r["moegirl"]["status"], "error")
            self.assertEqual(google.call_count, 2)
            self.assertEqual(google.call_args_list[0].args[0], "demo 公式")

    def test_dmhy(self):
        key = "a" * 40
        row = f"""<tr><td>2024/02/01 17:00</td><td><a href="/topics/list/sort_id/3">漫畫</a></td>
        <td><a href="/topics/view/123_demo.html">sample</a></td><td><a href="magnet:?xt=urn:btih:{key}"></a></td>
        <td>10MB</td><td>9</td><td>2</td><td>12</td><td>demo</td></tr>"""
        raw = '<title>動漫花園</title><table id="topic_list">' + row * 2 + "</table>"
        with patch.object(dmhy, "fetch", return_value=raw):
            self.assertEqual(len(dmhy.search("sample", "manga")["items"]), 1)
            self.assertFalse(dmhy.search("sample", "anime")["items"])
            self.assertFalse(dmhy.search("sample", "manga", min_seeds=10)["items"])
        with self.assertRaises(ValueError):
            dmhy.detail_url("https://invalid.example/topics/view/123_demo.html")
