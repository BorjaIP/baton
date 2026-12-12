import unittest
from unittest import mock

from baton import cli, store


class LoadRunTest(unittest.TestCase):
    def test_unknown_run_is_a_clean_message(self):
        with self.assertRaises(SystemExit) as raised:
            store.load_run("nope")
        self.assertIn("no run nope", str(raised.exception))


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
