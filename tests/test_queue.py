"""Exercise real SQLite jobs and concurrent Range workers with an offline source."""

import hashlib
import io
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from acg_hunter.downloaders import queue, transfer

CHUNK = 256 * 1024
PDF = b"%PDF-1.7\n" + b"x" * (3 * CHUNK) + b"\n%%EOF"
SHA = hashlib.sha256(PDF).hexdigest()
URL = "https://example.org/offline.pdf"


class QueueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.reads = []
        self.fail_second = False
        for context in [
            patch.dict(os.environ, ACGH_HOME=temp.name, ACGH_VAULT="0"),
            patch.object(transfer, "CHUNK", CHUNK),
            patch.object(transfer, "open_url", self.response),
        ]:
            context.start()
            self.addCleanup(context.stop)
        self.key = self.add("book.pdf")

    def add(self, name):
        return str(
            queue.dispatch(["add", URL, "--dest", str(self.root), "--name", name, "--sha256", SHA])[
                "id"
            ]
        )

    def response(self, url, headers):
        first, last = map(int, headers["Range"].removeprefix("bytes=").split("-"))
        if last:
            self.reads.append(first)
            if first == CHUNK and self.fail_second:
                raise HTTPError(url, 403, "fixture", {}, None)
        reply = io.BytesIO(PDF[first : last + 1])
        reply.status = 206
        reply.headers = Message()
        reply.headers["ETag"] = '"fixture"'
        reply.headers["Content-Type"] = "application/pdf"
        reply.headers["Content-Length"] = str(last - first + 1)
        reply.headers["Content-Range"] = f"bytes {first}-{last}/{len(PDF)}"
        return reply

    def state(self):
        return queue.dispatch(["list"])["items"][0]["state"]

    def run_job(self, action="run"):
        return queue.dispatch([action, self.key, "--authorized"])

    def interrupt_after_first_part(self, action):
        ready = threading.Event()
        release = threading.Event()
        checkpoint = transfer.checkpoint

        def gate(folder, index, write):
            if index == 0:
                result = checkpoint(folder, index, write)
                ready.set()
            if not release.wait(15):
                raise TimeoutError("control request timed out")
            return result if index == 0 else checkpoint(folder, index, write)

        with patch.object(transfer, "checkpoint", gate), ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.run_job)
            try:
                self.assertTrue(ready.wait(10))
                self.assertEqual(self.state(), "running")
                with self.assertRaisesRegex(ValueError, "already running"):
                    self.run_job("resume")
                queue.dispatch([action, self.key])
            finally:
                release.set()
            self.assertEqual(future.result(timeout=15)["status"], "stopped")
        self.assertFalse((self.root / "book.pdf").exists())
        self.assertEqual(len(list(self.root.glob(".acg-*/0.part"))), 1)

    def test_pause_resume_reuses_verified_part(self):
        self.interrupt_after_first_part("pause")
        self.assertEqual(self.state(), "paused")
        self.reads.clear()
        self.assertEqual(self.run_job("resume")["sha256"], SHA)
        self.assertNotIn(0, self.reads)
        self.assertEqual(self.state(), "saved")
        self.assertEqual((self.root / "book.pdf").read_bytes(), PDF)

    def test_cancel_is_terminal(self):
        self.interrupt_after_first_part("cancel")
        self.assertEqual(self.state(), "cancelled")
        for action in ("resume", "run"):
            with self.assertRaises(ValueError):
                self.run_job(action)

    def test_cancel_while_validating(self):
        validate = transfer.validate

        def cancel(path, ext):
            validate(path, ext)
            queue.dispatch(["cancel", self.key])

        with patch.object(transfer, "validate", cancel):
            self.assertEqual(self.run_job()["status"], "stopped")
        self.assertEqual(self.state(), "cancelled")
        self.assertFalse((self.root / "book.pdf").exists())

    def test_publication_conflict_rolls_back(self):
        target = self.root / "book.pdf"
        validate = transfer.validate

        def conflict(path, ext):
            validate(path, ext)
            target.write_bytes(b"previous file")

        with patch.object(transfer, "validate", conflict), self.assertRaises(FileExistsError):
            self.run_job()
        self.assertEqual(target.read_bytes(), b"previous file")
        self.assertEqual(self.state(), "failed")

    def test_failed_job_retries_missing_or_corrupt_parts(self):
        self.fail_second = True
        with self.assertRaises(HTTPError) as error:
            self.run_job()
        self.assertEqual(error.exception.code, 403)
        self.assertEqual(self.state(), "failed")
        (first,) = self.root.glob(".acg-*/0.part")
        first.write_bytes(b"damaged")
        self.fail_second = False
        self.reads.clear()
        self.assertEqual(self.run_job("resume")["sha256"], SHA)
        self.assertIn(0, self.reads)
        self.assertIn(CHUNK, self.reads)

    def test_three_workers_check_state_concurrently(self):
        barrier = threading.Barrier(3, timeout=10)
        checkpoint = transfer.checkpoint

        def synchronize(folder, index, write):
            if index < 3:
                barrier.wait()
            return checkpoint(folder, index, write)

        with patch.object(transfer, "checkpoint", synchronize):
            for i in range(6):
                if i:
                    self.key = self.add(f"book-{i}.pdf")
                self.assertEqual(self.run_job()["sha256"], SHA)
                self.assertEqual(self.state(), "saved")
