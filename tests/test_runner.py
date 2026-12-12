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
