import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from baton.agents import Acpx, AcpxMissing
from baton.runs import CwdMissing, RunStore, Runner

FIXTURES = Path(__file__).parent / "fixtures"


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.script = self.tmp / "fake-acpx"
        shutil.copyfile(FIXTURES / "fake_acpx.py", self.script)
        self.script.chmod(self.script.stat().st_mode | stat.S_IEXEC)
        os.environ["BATON_ACPX"] = str(self.script)
        os.environ["BATON_FAKE_ARCHIVE"] = str(FIXTURES / "session.json")
        self.store = RunStore(home=self.tmp / "home")

    def tearDown(self):
        os.environ.pop("BATON_ACPX", None)
        os.environ.pop("BATON_FAKE_ARCHIVE", None)

    def runner(self) -> Runner:
        return Runner(acpx=Acpx(), store=self.store)

    def test_records_failure_usage_answer_and_model(self):
        run = self.runner().start("claude", "do it", cwd=str(self.tmp))
        self.assertEqual(run.rc, 1)
        self.assertEqual(run.kind, "quota")
        self.assertEqual(run.answer, "done")
        self.assertEqual(run.usage["used"], 17854)
        self.assertEqual(run.model, "claude-sonnet")
        self.assertTrue((self.store.dir(run.id) / "run.json").exists())

    def test_ensures_the_session_before_prompting(self):
        calls = self.tmp / "calls.log"
        script = self.tmp / "logging-acpx"
        script.write_text("#!/bin/sh\n" + f'echo "$@" >> {calls}\n' + "exit 0\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        os.environ["BATON_ACPX"] = str(script)
        self.runner().start("claude", "do it", cwd=str(self.tmp), session="probe")
        self.assertIn("sessions ensure --name probe", calls.read_text())

    def test_a_failed_ensure_is_auth_not_no_session(self):
        os.environ["FAKE_ACPX_ENSURE_FAIL"] = "1"
        try:
            run = self.runner().start("codex", "do it", cwd=str(self.tmp))
        finally:
            os.environ.pop("FAKE_ACPX_ENSURE_FAIL", None)
        self.assertEqual(run.kind, "auth")
        self.assertIn("Authentication", run.reason or "")
        self.assertEqual(run.answer, None)

    def test_delta_is_per_run_not_per_session(self):
        first = self.runner().start("claude", "one", cwd=str(self.tmp), session="s")
        second = self.runner().start("claude", "two", cwd=str(self.tmp), session="s")
        self.assertEqual(first.usage["delta"], 17854)
        self.assertEqual(second.usage["delta"], 0)

    def test_a_restarted_session_counter_is_the_whole_run(self):
        from baton.runs import Run
        from baton.runs.runner import _delta

        earlier = Run(id="20260101T000000-a", agent="claude", session="s", cwd="/tmp",
                      prompt="x", started=1.0, usage={"used": 20559})
        self.store.save(earlier)
        later = Run(id="20260101T000001-b", agent="claude", session="s", cwd="/tmp",
                    prompt="x", started=2.0, usage={"used": 17740})
        self.assertEqual(_delta(self.store, later), 17740)

    def test_a_failed_run_is_marked_failed(self):
        self.assertTrue(self.runner().start("claude", "do it", cwd=str(self.tmp)).failed)

    def test_a_missing_directory_is_a_clean_error(self):
        with self.assertRaises(CwdMissing) as raised:
            self.runner().start("claude", "do it", cwd=str(self.tmp / "gone"))
        self.assertIn("no such directory", str(raised.exception))
        self.assertFalse((self.store.home / "runs").exists())

    def test_missing_binary_is_a_clean_error(self):
        os.environ["BATON_ACPX"] = str(self.tmp / "nope")
        with self.assertRaises(AcpxMissing) as raised:
            self.runner().start("claude", "do it", cwd=str(self.tmp))
        self.assertIn("not on PATH", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
