import unittest
from unittest import mock

from baton import cli
from baton.runs import RunStore


class DispatchTest(unittest.TestCase):
    def test_handoff_is_dispatched(self):
        with mock.patch.object(cli.RunStore, "load", side_effect=SystemExit("stop")):
            with self.assertRaises(SystemExit):
                cli.main(["handoff", "--to", "codex"])

    def test_hop_is_gone(self):
        with mock.patch("sys.stderr"):
            with self.assertRaises(SystemExit):
                cli.main(["hop", "--to", "codex"])

    def test_unknown_run_stops_cleanly(self):
        with mock.patch.object(RunStore, "home", property(lambda self: __import__("pathlib").Path("/tmp/baton-empty-runs"))):
            with self.assertRaises(SystemExit) as raised:
                cli.main(["status", "--run", "nope"])
        self.assertIn("no run nope", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
