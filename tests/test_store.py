import json
import tempfile
import unittest
from pathlib import Path

from baton.runs import Run, RunStore


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = RunStore(home=self.tmp)

    def test_unknown_run_is_a_clean_message_and_writes_nothing(self):
        with self.assertRaises(SystemExit) as raised:
            self.store.load("nope")
        self.assertIn("no run nope", str(raised.exception))
        self.assertEqual(sorted(p.name for p in (self.tmp / "runs").iterdir()), [])

    def test_round_trip(self):
        run = Run(id="20260101T000000-x", agent="claude", session="baton", cwd="/tmp",
                  prompt="do", started=1.0, usage={"used": 5})
        self.store.save(run)
        run_id, loaded = self.store.load()
        self.assertEqual(run_id, run.id)
        self.assertEqual(loaded.usage["used"], 5)
        self.assertEqual(json.loads((self.tmp / "runs" / run.id / "run.json").read_text())["agent"], "claude")

    def test_latest_ignores_files(self):
        self.store.dir("20260101T000000-a")
        (self.tmp / "runs" / "notes.txt").write_text("x")
        self.assertEqual(self.store.latest_id(), "20260101T000000-a")


if __name__ == "__main__":
    unittest.main()
