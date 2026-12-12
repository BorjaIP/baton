import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from baton import errors, runner


class ClassifyTest(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(errors.classify(0, "")[0], "ok")

    def test_quota_beats_generic_error(self):
        kind, reason = errors.classify(1, "[acpx] error: usage limit reached for this account")
        self.assertEqual(kind, "quota")
        self.assertIn("usage limit", reason)

    def test_auth(self):
        self.assertEqual(errors.classify(1, "RUNTIME AUTH_REQUIRED")[0], "auth")

    def test_timeout(self):
        self.assertEqual(errors.classify(3, "")[0], "timeout")

    def test_plain_error(self):
        self.assertEqual(errors.classify(1, "boom")[0], "error")


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = Path(self.tmp) / "home"
        self.script = Path(self.tmp) / "fake-acpx"
        self.script.write_text(
            "#!/bin/sh\n"
            'printf \'%s\\n\' \'{"jsonrpc":"2.0","method":"session/update","params":{"usage":{"input":3,"output":4}}}\'\n'
            "echo '[acpx] error: usage limit reached' >&2\n"
            "exit 1\n"
        )
        self.script.chmod(self.script.stat().st_mode | stat.S_IEXEC)
        os.environ["BATON_ACPX"] = str(self.script)
        os.environ["BATON_HOME"] = str(self.home)

    def tearDown(self):
        os.environ.pop("BATON_ACPX", None)
        os.environ.pop("BATON_HOME", None)

    def test_run_records_quota_and_tokens(self):
        payload = runner.run("claude", "do it", cwd=self.tmp)
        self.assertEqual(payload["rc"], 1)
        self.assertEqual(payload["kind"], "quota")
        self.assertEqual(payload["tokens"]["input"], 3)
        record = self.home / "runs" / payload["id"] / "run.json"
        self.assertTrue(record.exists())
        self.assertEqual(json.loads(record.read_text())["agent"], "claude")


if __name__ == "__main__":
    unittest.main()
