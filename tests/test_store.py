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

    def test_records_written_before_usage_load(self):
        legacy = self.tmp / "runs" / "20260101T000000-old"
        legacy.mkdir(parents=True)
        (legacy / "run.json").write_text(json.dumps({
            "id": "20260101T000000-old", "agent": "claude", "session": "baton", "cwd": "/tmp",
            "prompt": "do", "started": 1.0, "tokens": {"used": 9, "size": 100},
            "usage": {"used": 4},
        }))
        current = Run(id="20260101T000001-new", agent="claude", session="baton", cwd="/tmp",
                      prompt="do", started=2.0, usage={"used": 10})
        previous = self.store.previous(current)
        assert previous is not None
        self.assertEqual(previous.id, "20260101T000000-old")


class IdTest(unittest.TestCase):
    def test_two_runs_in_the_same_second_get_different_ids(self):
        import tempfile
        from pathlib import Path

        from baton.runs import RunStore

        store = RunStore(home=Path(tempfile.mkdtemp()))
        first = store.new_id("claude")
        store.dir(first)
        self.assertNotEqual(store.new_id("claude"), first)

    def test_parallel_runs_never_share_an_id(self):
        from concurrent.futures import ThreadPoolExecutor

        store = RunStore(home=Path(tempfile.mkdtemp()))
        with ThreadPoolExecutor(max_workers=16) as pool:
            ids = list(pool.map(store.new_id, ["claude"] * 64))
        self.assertEqual(len(set(ids)), 64)


if __name__ == "__main__":
    unittest.main()
