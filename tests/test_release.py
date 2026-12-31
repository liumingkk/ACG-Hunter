import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from acg_hunter.core.backup import dispatch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit  # noqa: E402
import package_source  # noqa: E402
from bundle import semver, version_at  # noqa: E402


class ConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "config.toml"
        self.file = self.root / "demo.acgh-backup.json"
        env = patch.dict(
            os.environ, ACGH_CONFIG=str(self.path), ACGH_PROXY="http://example.invalid:9191"
        )
        env.start()
        self.addCleanup(env.stop)

    def test_portable_round_trip(self):
        self.path.write_text('# private comment\nlimit = 9\nproxy = "direct"\nvault = false')
        dispatch(["backup", str(self.file)])
        cfg = json.loads(self.file.read_bytes())
        self.assertEqual(cfg["settings"], {"limit": 9, "proxy": "direct", "vault": False})
        self.assertNotIn("private", self.file.read_text())
        with self.assertRaises(FileExistsError):
            dispatch(["backup", str(self.file)])
        self.path.write_text("limit=3")
        restore = ["restore", str(self.file)]
        self.assertEqual(dispatch(restore)["status"], "preview")
        self.assertEqual(self.path.read_text(), "limit=3")
        r = dispatch([*restore, "--apply"])
        self.assertIn("limit = 9", self.path.read_text())
        self.assertEqual(dispatch([*restore, "--apply"])["status"], "unchanged")
        dispatch(["restore", r["rollback"], "--apply"])
        self.assertIn("limit = 3", self.path.read_text())

    def test_reject_unsafe(self):
        for raw in ['token="ignored"', 'proxy="http://u:pw@host:89"', "limit=true", 'vault="false"']:
            self.path.write_text(raw)
            with self.assertRaises(ValueError):
                dispatch(["backup", str(self.file)])
        self.assertFalse(self.file.exists())
        self.path.write_text("limit=1")
        dispatch(["backup", str(self.file)])
        orig = json.loads(self.file.read_bytes())
        for change in [{"limit": 2}, {"token": "a"}, {"proxy": "file:///tmp"}]:
            d = json.loads(json.dumps(orig))
            d["settings"].update(change)
            self.file.write_text(json.dumps(d))
            with self.assertRaises(ValueError):
                dispatch(["restore", str(self.file), "--apply"])
            self.assertEqual(self.path.read_text(), "limit=1")

    def test_missing_and_failed_replace(self):
        self.assertTrue(dispatch(["backup", str(self.file)])["defaults"])
        self.assertFalse(self.path.exists())
        args = ["restore", str(self.file), "--apply"]
        self.assertEqual(dispatch(args)["status"], "restored")
        self.path.write_text("limit=1")
        with patch("acg_hunter.core.backup.os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                dispatch(args)
        self.assertEqual(self.path.read_text(), "limit=1")


class ReleaseTests(unittest.TestCase):
    def test_archive_rejections(self):
        for name in [
            "../f",
            "x/../f",
            "C:/settings",
            r"x\file",
            ".env.local",
            "a.acgh-backup.json",
            "db.sqlite",
            "secrets/key",
            "package/bin/library.DLL",
            "vendor/module.whl",
            "acg-hunter/avatars/expert.png",
            "assets/archive.zip",
        ]:
            with self.assertRaises(SystemExit):
                audit.check(name, b"")
        with self.assertRaises(SystemExit):
            audit.check("readme", b"Bearer " + b"A" * 28)
        with self.assertRaises(SystemExit):
            audit.check("notes", b"ACG_SERPER_API_KEY=" + b"B" * 25)
        with tempfile.TemporaryDirectory() as t:
            for link in (False, True):
                with zipfile.ZipFile(Path(t) / "x.zip", "w") as z:
                    entry = zipfile.ZipInfo("file")
                    if link:
                        entry.external_attr = 0o120777 << 16
                    z.writestr(entry, "x")
                    z.writestr("FILE", "y")
                with self.assertRaises(ValueError):
                    audit.audit(Path(t))

    def test_notice_locations_and_contents(self):
        for archive, prefix in [
            ("acg_hunter-2.0.0-py3-none-any.whl", "acg_hunter-2.0.0.dist-info/licenses"),
            ("acg_hunter-2.0.0.tar.gz", "acg_hunter-2.0.0"),
            ("ACG-Hunter-2.0.0-source.zip", "ACG-Hunter"),
            ("acg-hunter-workbuddy-2.0.0.zip", "acg-hunter"),
        ]:
            entries = {f"{prefix}/{name}": (ROOT / name).read_bytes() for name in audit.NOTICES}
            audit.verify_notices(Path(archive), entries, ROOT)
            for key in entries:
                with self.subTest(archive=archive, key=key):
                    modified = dict(entries)
                    modified[key] = b"changed"
                    with self.assertRaises(ValueError):
                        audit.verify_notices(Path(archive), modified, ROOT)
                    modified["elsewhere/" + key] = modified.pop(key)
                    with self.assertRaises(ValueError):
                        audit.verify_notices(Path(archive), modified, ROOT)
        with self.assertRaises(SystemExit):
            audit.check("assets/unknown.dat", b"a\x00b")

    def test_legacy_review(self):
        from review_legacy import report

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = "def old(x):\n" + "    x=x+1\n" * 16 + "    return x\n"
            with zipfile.ZipFile(folder / "acg-hunter-1.0.zip", "w") as z:
                z.writestr("skills/book-download/demo.py", source)
                z.writestr("ignored.py", "not valid python !!!")
            ref = folder / "ref.zip"
            with zipfile.ZipFile(ref, "w") as z:
                z.writestr(
                    "changed.py", source.replace("old", "other").replace("x", "y").replace("1", "2")
                )
            result = report(folder, [ref])
            self.assertEqual(result["unique"], 1)
            self.assertEqual(result["parse_errors"], 0)
            self.assertEqual(result["upstream"][0]["exact"], 0)
            self.assertEqual(result["upstream"][0]["functions"], 1)

    def test_git_snapshot(self):
        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ):
            # Never inherit an unrelated worktree, index or credential helper.
            for key in list(os.environ):
                if key.startswith("GIT_"):
                    del os.environ[key]
            os.environ.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
            root = Path(t)

            def run(*args):
                subprocess.run(["git", *args], cwd=root, check=True)

            run("init", "-q")
            (root / "a.txt").write_bytes(b"committed")
            (root / ".gitignore").write_text("*.log\n")
            run("add", "--all")
            run(
                "-c",
                "user.name=fixture",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-qm",
                "fixture",
            )
            with patch.object(package_source, "ROOT", root):
                (root / "ignored.log").write_text("private")
                commit = package_source.head()
                f = root / "other"
                f.write_text("untracked")
                with self.assertRaises(ValueError):
                    package_source.head()
                f.unlink()
                (root / "a.txt").write_text("dirty")
                with self.assertRaises(ValueError):
                    package_source.head()
                out = root / "snapshot"
                self.assertEqual(package_source.export(commit, out), [".gitignore", "a.txt"])
                self.assertEqual((out / "a.txt").read_bytes(), b"committed")

    def test_version_and_sbom(self):
        from acg_hunter import __version__

        self.assertEqual(version_at(ROOT), __version__)
        self.assertNotIn("rc", semver("2.0.0"))
        self.assertEqual(semver("1.0.0rc3"), "1.0.0-rc.3")
        self.assertEqual(semver("2.0.0rc2.post1"), "2.0.0-rc.2.1")
        subprocess.run([sys.executable, "-B", ROOT / "scripts/sbom.py", "--check"], check=True)
