import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
    import audit_history as audit


class History(unittest.TestCase):
    def test_scoped_fixtures(self):
        for path, fixture in audit.FIXTURES.items():
            self.assertEqual(list(audit.inspect(fixture, names={path})), [])
            self.assertIn("token", audit.inspect(fixture, names={path, b"src/file.py"}))
            self.assertIn("token", audit.inspect(fixture + fixture, names={path}))
        self.assertIn("identity", audit.inspect(b"author demo <demo@example.org> 0 +0000", True))
        self.assertIn("sensitive", audit.inspect(b"e" * 40))

    def test_deleted_secret_and_annotated_tag(self):
        # A synthetic repository must not inherit the caller's index, signing hooks or identity.
        clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        clean.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(audit, "ROOT", Path(tmp)),
            patch.dict(os.environ, clean, clear=True),
        ):

            def git(*args):
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.name=test",
                        "-c",
                        "user.email=test@users.invalid",
                        "-c",
                        "commit.gpgsign=false",
                        "-c",
                        "tag.gpgsign=false",
                        *args,
                    ],
                    check=True,
                    cwd=tmp,
                    capture_output=True,
                )

            git("init")
            token = "ghp_" + "x" * 36
            file = Path(tmp) / "sample.txt"
            file.write_text(token)
            git("add", "sample.txt")
            git("commit", "-m", "example")
            git("tag", "-a", "test", "-m", "example")
            file.write_text("safe")
            git("commit", "-am", "replace")
            log = io.StringIO()
            with contextlib.redirect_stdout(log):
                self.assertTrue(audit.scan())
            self.assertNotIn(token, log.getvalue())
            self.assertNotIn("sample.txt", log.getvalue())
            report = json.loads(log.getvalue())
            self.assertEqual(report["objects"]["tag"], 1)
            self.assertEqual(report["objects"]["commit"], 2)
            self.assertEqual([item[1] for item in report["findings"]], ["token"])
