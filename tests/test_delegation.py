import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from baton.delegation import DelegationEngine
from baton.runs import Run
from baton.service import BatonService


class DelegationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        self.repo = self.root / "sample-repo"
        self.repo.mkdir()
        subprocess.run(["git", "-C", str(self.repo), "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "t@example.com"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "Test"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "--allow-empty", "-m", "init"], check=True, capture_output=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_parallel_execution_preserves_order_and_isolates_errors(self) -> None:
        runner = mock.MagicMock()
        svc = BatonService(home=self.home, runner=runner)

        def fake_start(agent, prompt, cwd=".", session="baton", **_kwargs):
            if agent == "boom":
                raise RuntimeError("agent exploded")
            rc = 1 if agent == "fail" else 0
            kind = "crash" if rc else "ok"
            return Run(id=f"id-{agent}", agent=agent, session=session, cwd=cwd, prompt=prompt, started=1.0, rc=rc, kind=kind)

        runner.start.side_effect = fake_start
        res = svc.delegate(
            [
                {"agent": "claude", "prompt": "p1", "name": "first", "cwd": str(self.repo)},
                {"agent": "boom", "prompt": "p2", "cwd": str(self.repo)},
                {"agent": "fail", "prompt": "p3", "name": "third", "cwd": str(self.repo)},
            ],
            max_workers=3,
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["total"], 3)
        self.assertEqual(res["succeeded"], 1)
        self.assertEqual(res["failed"], 2)
        self.assertEqual([r["name"] for r in res["results"]], ["first", "task-2", "third"])
        self.assertEqual(res["results"][1]["kind"], "error")
        self.assertIn("exploded", res["results"][1]["error"])

    def test_worktree_isolation_creates_detached_worktree(self) -> None:
        runner = mock.MagicMock()
        svc = BatonService(home=self.home, runner=runner)

        def fake_start(agent, prompt, cwd=".", session="baton", **_kwargs):
            return Run(id="r-wt", agent=agent, session=session, cwd=cwd, prompt=prompt, started=1.0, rc=0, kind="ok")

        runner.start.side_effect = fake_start
        res = DelegationEngine(svc).run(
            [{"agent": "codex", "prompt": "review", "name": "rev-1", "cwd": str(self.repo)}],
            max_workers=1,
            isolate="worktree",
        )
        self.assertTrue(res["ok"])
        wt_path = Path(res["results"][0]["worktree"])
        self.assertTrue(wt_path.is_dir())
        self.assertEqual(wt_path.parent, self.root / "sample-repo-worktrees")
        self.assertTrue(wt_path.name.startswith("baton-"))
        self.assertEqual(res["results"][0]["cwd"], str(wt_path))

    def test_same_name_tasks_get_their_own_worktree_at_the_same_subfolder(self) -> None:
        inner = self.repo / "pkg"
        inner.mkdir()
        (inner / "a.txt").write_text("a")
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-m", "pkg"], check=True, capture_output=True)
        runner = mock.MagicMock()
        runner.start.side_effect = lambda agent, prompt, cwd=".", session="baton", **_: Run(
            id="r", agent=agent, session=session, cwd=cwd, prompt=prompt, started=1.0)
        svc = BatonService(home=self.home, runner=runner)
        task = {"agent": "codex", "prompt": "p", "name": "same", "cwd": str(inner)}
        res = svc.delegate([dict(task) for _ in range(4)], isolate="worktree")
        self.assertTrue(res["ok"], res)
        roots = {item["worktree"] for item in res["results"]}
        self.assertEqual(len(roots), 4)
        for item in res["results"]:
            self.assertEqual(item["cwd"], str(Path(item["worktree"]) / "pkg"))
        self.assertEqual(len({item["session"] for item in res["results"]}), 4)

    def test_bad_tasks_and_clean_exits_do_not_abort_the_siblings(self) -> None:
        def fake_start(agent, prompt, cwd=".", session="baton", approve=None, **_kwargs):
            if agent == "exit":
                raise SystemExit("baton: no run x")
            return Run(id="r", agent=agent, session=session, cwd=cwd, prompt=prompt, started=1.0, answer=str(approve))

        runner = mock.MagicMock()
        runner.start.side_effect = fake_start
        res = BatonService(home=self.home, runner=runner).delegate([
            {"agent": "exit", "prompt": "p"},
            {"agent": "claude"},
            {"prompt": "p"},
            "nonsense",
            {"agent": "claude", "prompt": "p", "approve": False},
            {"agent": "claude", "prompt": "p", "approve": True},
        ])
        self.assertEqual([item["ok"] for item in res["results"]], [False, False, False, False, True, True])
        self.assertIn("no run x", res["results"][0]["error"])
        self.assertIn("no prompt", res["results"][1]["error"])
        self.assertIn("no agent", res["results"][2]["error"])
        self.assertEqual([item["answer"] for item in res["results"][4:]], ["None", "--approve-all"])


if __name__ == "__main__":
    unittest.main()
