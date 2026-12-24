import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from baton.agents import BatonConfig, CooldownStore
from baton.runs import Run, RunStore
from baton.service import BatonService, HandoffError


def _completed(rc: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(["acpx"], rc, stdout=stdout, stderr=stderr)


class BatonServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.cwd = Path(self.tmp.name) / "repo"
        self.cwd.mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_shared_home_wiring_and_status(self) -> None:
        svc = BatonService(home=self.home)
        self.assertEqual(svc.store.home, self.home)
        self.assertEqual(svc.config.home, self.home)
        self.assertEqual(svc.cooldowns.home, self.home)
        self.assertEqual(svc.registry.config.home, self.home)
        self.assertEqual(svc.runner.store.home, self.home)

        run = Run(id="r1", agent="claude", session="s1", cwd=str(self.cwd), prompt="hi", started=1.0, rc=0, kind="ok")
        svc.store.save(run)
        status = svc.status("r1")
        self.assertEqual(status["id"], "r1")
        self.assertEqual(status["agent"], "claude")

    def test_handoff_guards(self) -> None:
        svc = BatonService(home=self.home)
        ok_run = Run(id="r-ok", agent="claude", session="s1", cwd=str(self.cwd), prompt="hi", started=1.0, rc=0, kind="ok")
        svc.store.save(ok_run)
        with self.assertRaises(HandoffError) as err:
            svc.handoff("codex", run_id="r-ok")
        self.assertEqual(err.exception.code, 2)

        no_sess = Run(id="r-ns", agent="claude", session="s1", cwd=str(self.cwd), prompt="hi", started=1.0, rc=1, kind="no-session")
        svc.store.save(no_sess)
        with self.assertRaises(HandoffError) as err2:
            svc.handoff("codex", run_id="r-ns")
        self.assertEqual(err2.exception.code, 4)

        auth_closed = Run(id="r-auth", agent="claude", session="s1", cwd=str(self.cwd), prompt="hi", started=1.0, rc=1, kind="auth", session_opened=False)
        svc.store.save(auth_closed)
        with self.assertRaises(HandoffError) as err3:
            svc.handoff("codex", run_id="r-auth")
        self.assertEqual(err3.exception.code, 4)

    def test_handoff_export_fallback_to_events_and_launch(self) -> None:
        acpx = mock.MagicMock()
        acpx.close.return_value = 0
        acpx.export.return_value = _completed(1, stderr="export broke")
        runner = mock.MagicMock()
        svc = BatonService(home=self.home, acpx=acpx, runner=runner)

        prev = Run(
            id="r-prev",
            agent="agy",
            harness="antigravity",
            raw_command="agy acp",
            session="s1",
            cwd=str(self.cwd),
            prompt="fix bug",
            started=1.0,
            rc=1,
            kind="quota",
            session_opened=True,
        )
        svc.store.save(prev)
        events = svc.store.dir("r-prev") / "events.ndjson"
        events.write_text(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "halfway"}}}}) + "\n")

        next_run = Run(id="r-next", agent="codex@gpt-5", session="codex-gpt-5-handoff-r-prev", cwd=str(self.cwd), prompt="...", started=2.0, rc=0, kind="ok")
        svc.store.save(next_run)
        runner.start.return_value = next_run

        result = svc.handoff("codex@gpt-5", run_id="r-prev", model="gpt-5", timeout=30.0)
        self.assertTrue(result["launched"])
        self.assertTrue((svc.store.dir("r-next") / "HANDOFF.md").exists())
        _, kwargs = runner.start.call_args
        self.assertEqual(kwargs["session"], "codex-gpt-5-handoff-r-prev")
        self.assertEqual(kwargs["model"], "gpt-5")
        self.assertEqual(kwargs["timeout"], 30.0)
        self.assertEqual(kwargs["handoff_from"], "r-prev")

    def test_handoff_no_launch_and_export_error(self) -> None:
        acpx = mock.MagicMock()
        acpx.close.return_value = 0
        acpx.export.return_value = _completed(1, stderr="boom")
        svc = BatonService(home=self.home, acpx=acpx)

        prev = Run(id="r-fail", agent="claude", session="s1", cwd=str(self.cwd), prompt="hi", started=1.0, rc=1, kind="crash", session_opened=False)
        svc.store.save(prev)
        with self.assertRaises(HandoffError) as err:
            svc.handoff("codex", run_id="r-fail")
        self.assertEqual(err.exception.code, 1)

        prev.rc = 0
        prev.kind = "ok"
        prev.session_opened = True
        svc.store.save(prev)
        acpx.export.return_value = _completed(0)
        (svc.store.dir("r-fail") / "session.json").write_text(json.dumps({"history": []}))
        res = svc.handoff("codex", run_id="r-fail", force=True, no_launch=True)
        self.assertFalse(res["launched"])
        self.assertTrue(Path(res["handoff"]).exists())

    def test_run_marks_quota_and_failover_skips_cooled(self) -> None:
        runner = mock.MagicMock()
        acpx = mock.MagicMock()
        acpx.close.return_value = 0
        acpx.export.return_value = _completed(1, stderr="no session")
        svc = BatonService(home=self.home, acpx=acpx, runner=runner)
        svc.cooldowns.mark("claude", seconds=600, reason="429")

        r1 = Run(id="r1", agent="codex", session="s1", cwd=str(self.cwd), prompt="hi", started=1.0, rc=1, kind="quota", reason="rate limit", session_opened=False)
        r2 = Run(id="r2", agent="gemini", session="gemini-retry-r1", cwd=str(self.cwd), prompt="hi", started=2.0, rc=0, kind="ok")
        svc.store.save(r1)
        svc.store.save(r2)
        runner.start.side_effect = [r1, r2]

        final = svc.run("claude", "hi", cwd=str(self.cwd), fallback="codex,gemini")
        self.assertEqual(final.id, "r2")
        self.assertEqual(runner.start.call_args_list[0].args[0], "codex")
        self.assertEqual(runner.start.call_args_list[1].args[0], "gemini")
        self.assertTrue(svc.cooldowns.is_active("codex"))

    def test_failover_falls_back_when_all_cooled_and_handoffs_when_opened(self) -> None:
        runner = mock.MagicMock()
        acpx = mock.MagicMock()
        acpx.close.return_value = 0
        acpx.export.return_value = _completed(0)
        svc = BatonService(home=self.home, acpx=acpx, runner=runner)
        svc.cooldowns.mark("claude", seconds=600)
        svc.cooldowns.mark("codex", seconds=600)

        r1 = Run(id="r1", agent="claude", session="s1", cwd=str(self.cwd), prompt="hi", started=1.0, rc=1, kind="quota", reason="limit", session_opened=True)
        r2 = Run(id="r2", agent="codex", session="codex-handoff-r1", cwd=str(self.cwd), prompt="...", started=2.0, rc=1, kind="quota", reason="limit2")
        svc.store.save(r1)
        svc.store.save(r2)
        (svc.store.dir("r1") / "session.json").write_text(json.dumps({"history": []}))
        runner.start.side_effect = [r1, r2]

        final = svc.run_with_failover("claude", "hi", fallback="codex", cwd=str(self.cwd))
        self.assertEqual(final.id, "r2")
        self.assertTrue(svc.cooldowns.is_active("codex"))

    def test_agents_and_configure(self) -> None:
        svc = BatonService(home=self.home)
        svc.configure("set_alias", name="work", harness="claude", model="sonnet", env={"A": "1"})
        svc.configure("set_pool", name="fast", targets=["work", "codex"])
        svc.configure("set_harness", name="claude", model="opus")
        svc.cooldowns.mark("claude", seconds=600)

        info = svc.agents()
        self.assertIn("fast", info["pools"])
        self.assertIn("claude", info["cooldowns"])
        self.assertTrue(any(a["name"] == "work" and a["cooled_down"] for a in info["aliases"]))

        self.assertTrue(svc.configure("clear_cooldown", target="claude")["cleared"])
        self.assertTrue(svc.configure("remove_alias", name="work")["removed"])
        self.assertTrue(svc.configure("remove_pool", name="fast")["removed"])
        with self.assertRaises(ValueError):
            svc.configure("bogus")

    def test_secrets_are_neither_reported_nor_put_in_the_command(self) -> None:
        svc = BatonService(home=self.home)
        reply = svc.configure("set_alias", name="keyed", harness="claude", env={"ANTHROPIC_API_KEY": "sk-hidden"})
        self.assertNotIn("sk-hidden", json.dumps([reply, svc.agents()]))
        resolved = svc.registry.resolve("keyed")
        self.assertEqual(resolved.env["ANTHROPIC_API_KEY"], "sk-hidden")
        self.assertTrue(resolved.raw_command.startswith("env BATON_ALIAS=keyed npx "))

    def test_configure_validates_its_input(self) -> None:
        svc = BatonService(home=self.home)
        svc.configure("set_alias", name="home", harness="claude", env={"CLAUDE_CONFIG_DIR": "~/alt"})
        self.assertEqual(svc.config.aliases["home"]["env"]["CLAUDE_CONFIG_DIR"], str(Path.home() / "alt"))
        self.assertEqual(svc.configure("set_pool", name="p", targets="claude, codex")["targets"], ["claude", "codex"])
        for action, fields in (
            ("set_alias", {"name": "x"}),
            ("set_alias", {"name": "x", "harness": "home"}),
            ("set_alias", {"harness": "claude"}),
            ("set_pool", {"name": "x", "targets": []}),
        ):
            with self.subTest(action=action, fields=fields), self.assertRaises(ValueError):
                svc.configure(action, **fields)

    def test_a_running_record_needs_force_and_an_empty_export_uses_the_events(self) -> None:
        acpx = mock.MagicMock()
        svc = BatonService(home=self.home, acpx=acpx)
        svc.store.save(Run(id="r", agent="claude", session="s", cwd=str(self.cwd), prompt="the goal", started=1.0,
                           kind="running", harness="claude", session_opened=True))
        with self.assertRaises(HandoffError) as err:
            svc.handoff("codex", run_id="r")
        self.assertIn("running", str(err.exception))
        acpx.export.return_value = _completed(0)
        (svc.store.dir("r") / "session.json").write_text("not json")
        result = svc.handoff("codex", run_id="r", force=True, no_launch=True)
        self.assertIn("the goal", Path(result["handoff"]).read_text())


if __name__ == "__main__":
    unittest.main()
