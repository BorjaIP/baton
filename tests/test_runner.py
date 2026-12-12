import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from baton import errors, runner

FAKE = '''#!/usr/bin/env python3
import json, os, shutil, sys
args = sys.argv[1:]
if "sessions" in args and "export" in args:
    shutil.copyfile(os.environ["BATON_FAKE_ARCHIVE"], args[args.index("--output") + 1])
    print("exported")
    sys.exit(0)
if "sessions" in args:
    print("ok")
    sys.exit(0)
print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
    "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "done"}}}}))
print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
    "sessionUpdate": "usage_update", "used": 17854, "size": 1000000,
    "cost": {"amount": 0.02, "currency": "USD"},
    "_meta": {"_claude/model": "claude-sonnet"}}}}))
sys.stderr.write("[acpx] error: usage limit reached\\n")
sys.exit(1)
'''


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
        self.script.write_text(FAKE)
        self.script.chmod(self.script.stat().st_mode | stat.S_IEXEC)
        self.archive = Path(self.tmp) / "session.json"
        self.archive.write_text(json.dumps({"format_version": 1, "history": []}))
        os.environ["BATON_ACPX"] = str(self.script)
        os.environ["BATON_HOME"] = str(self.home)
        os.environ["BATON_FAKE_ARCHIVE"] = str(self.archive)

    def tearDown(self):
        for key in ("BATON_ACPX", "BATON_HOME", "BATON_FAKE_ARCHIVE"):
            os.environ.pop(key, None)

    def test_run_records_usage_and_failure(self):
        payload = runner.run("claude", "do it", cwd=self.tmp)
        self.assertEqual(payload["rc"], 1)
        self.assertEqual(payload["kind"], "quota")
        self.assertEqual(payload["usage"]["used"], 17854)
        self.assertEqual(payload["model"], "claude-sonnet")
        self.assertEqual(payload["answer"], "done")
        record = self.home / "runs" / payload["id"] / "run.json"
        self.assertTrue(record.exists())
        self.assertEqual(json.loads(record.read_text())["agent"], "claude")

    def test_run_ensures_the_session_first(self):
        calls = Path(self.tmp) / "calls.log"
        script = Path(self.tmp) / "logging-acpx"
        script.write_text(
            "#!/bin/sh\n"
            f'echo "$@" >> {calls}\n'
            "exit 0\n"
        )
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        os.environ["BATON_ACPX"] = str(script)
        runner.run("claude", "do it", cwd=self.tmp, session="probe")
        self.assertIn("sessions ensure --name probe", calls.read_text())


if __name__ == "__main__":
    unittest.main()
