# SPDX-License-Identifier: Apache-2.0
"""Linux pseudo-terminal integration; these are not physical Pi tests."""
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux PTY integration")
class ConsolePTYTests(unittest.TestCase):
    def start(self, record, rows=24, columns=80):
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        self.original = termios.tcgetattr(self.slave)
        self.output = b""

        def attach():
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        self.process = subprocess.Popen(
            [sys.executable, str(ROOT / "console.py"), "--record", str(record)],
            stdin=self.slave, stdout=self.slave, stderr=self.slave,
            env={**os.environ, "TERM": "xterm-256color", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"},
            preexec_fn=attach,
        )
        self.addCleanup(self.cleanup)
        self.wait_for(lambda: b"\x1b[?2004h" in self.output)

    def drain(self):
        if select.select([self.master], [], [], 0.02)[0]:
            try:
                self.output += os.read(self.master, 65536)
            except OSError as error:
                if error.errno != errno.EIO:
                    raise

    def wait_for(self, predicate, timeout=4):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.drain()
            if predicate():
                return
        self.fail("PTY condition timed out: " + repr(self.output[-1000:]))

    def cleanup(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=2)
        os.close(self.master)
        os.close(self.slave)

    @staticmethod
    def records(path):
        try:
            return [json.loads(line) for line in path.read_text().splitlines()]
        except (OSError, ValueError):
            return []

    def assert_restored(self):
        self.wait_for(lambda: self.process.poll() is not None)
        self.drain()
        self.assertEqual(self.process.returncode, 0, self.output[-2000:])
        self.assertEqual(termios.tcgetattr(self.slave), self.original)
        self.assertIn(b"\x1b[?2004l", self.output)
        self.assertNotIn(b"Traceback", self.output)

    def test_unicode_paste_function_keys_resize_and_ctrl_c_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.jsonl"
            self.start(path)
            os.write(self.master, "qYael Méndez >_æ:\r".encode())
            self.wait_for(lambda: len(self.records(path)) >= 1)
            self.assertEqual(self.records(path)[0]["payload"]["text"], "qYael Méndez >_æ:")
            os.write(self.master, b"\t\x1b[200~j\n")
            time.sleep(0.05)  # allow an incomplete paste to reach the decoder
            fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 5, 20, 0, 0))
            os.kill(self.process.pid, signal.SIGWINCH)
            self.wait_for(lambda: b"Resize:" in self.output)
            os.write(self.master, b"q\x1b[201~\r")
            self.wait_for(lambda: len(self.records(path)) >= 2)
            self.assertEqual(self.records(path)[1]["payload"]["text"], "j q")
            os.write(self.master, b"\x1bOR\x1bOR")  # xterm F3, repeated
            self.wait_for(lambda: len(self.records(path)) >= 3)
            self.assertEqual(self.records(path)[2]["payload"]["capability"], "media.play")
            fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
            os.kill(self.process.pid, signal.SIGWINCH)
            os.write(self.master, b"\x03")
            self.assert_restored()
            records = self.records(path)
            self.assertEqual(len(records), 3)
            self.assertTrue(all(r["execution"] == "not_started" for r in records))

    def test_small_terminal_f10_normal_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            self.start(Path(directory) / "records.jsonl", rows=5, columns=20)
            os.write(self.master, b"\x1b[21~")  # xterm F10
            self.assert_restored()


if __name__ == "__main__":
    unittest.main()
