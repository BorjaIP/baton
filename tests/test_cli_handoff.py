import os
import tempfile
import unittest
from unittest import mock

from baton import cli, store


class LoadRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.environ.get("BATON_HOME")
        os.environ["BATON_HOME"] = self.tmp

    def tearDown(self):
        if self.home is None:
            os.environ.pop("BATON_HOME", None)
        else:
            os.environ["BATON_HOME"] = self.home

    def test_unknown_run_is_a_clean_message(self):
        with self.assertRaises(SystemExit) as raised:
            store.load_run("nope")
        self.assertIn("no run nope", str(raised.exception))

    def test_loading_a_run_creates_nothing(self):
        with self.assertRaises(SystemExit):
            store.load_run("nope")
        self.assertFalse((store.runs_dir() / "nope").exists())


class CommandTest(unittest.TestCase):
    def test_handoff_is_dispatched(self):
        with mock.patch.object(cli.store, "load_run", side_effect=SystemExit("stop")):
            with self.assertRaises(SystemExit):
                cli.main(["handoff", "--to", "codex"])

    def test_hop_is_gone(self):
        with self.assertRaises(SystemExit):
            with mock.patch("sys.stderr"):
                cli.main(["hop", "--to", "codex"])


if __name__ == "__main__":
    unittest.main()
