import unittest
from unittest import mock

from baton import cli


class DispatchTest(unittest.TestCase):
    def test_handoff_reaches_the_handoff_command(self):
        with mock.patch.object(cli.store, "load_run", side_effect=RuntimeError("no run")):
            with self.assertRaises(RuntimeError):
                cli.main(["handoff", "--to", "codex", "--run", "00000000T000000-zzz", "--no-launch"])


if __name__ == "__main__":
    unittest.main()
