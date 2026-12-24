import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from baton.agents import Acpx, AgentRegistry, BatonConfig, CooldownStore
from baton.service import BatonService

FIXTURES = Path(__file__).parent / "fixtures"


class FailoverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.script = self.tmp / "fake-acpx"
        shutil.copyfile(FIXTURES / "fake_acpx.py", self.script)
        self.script.chmod(self.script.stat().st_mode | stat.S_IEXEC)
        home = self.tmp / "home"
        config, cooldowns = BatonConfig(home=home), CooldownStore(home=home)
        registry = AgentRegistry(config=config, cooldowns=cooldowns, search_paths=[], user_home=self.tmp)
        self.svc = BatonService(
            home=home, acpx=Acpx(binary=str(self.script)), config=config, cooldowns=cooldowns, registry=registry
        )

    def limited(self, agents: str, **extra: str):
        return mock.patch.dict(os.environ, {
            "FAKE_ACPX_QUOTA_AGENTS": agents, "BATON_FAKE_ARCHIVE": str(FIXTURES / "session.json"), **extra,
        })

    def run_chain(self, agent, **options):
        return self.svc.run(agent, "build it", cwd=str(self.tmp), **options)

    def test_a_quota_hands_the_session_to_the_next_agent_and_cools_the_first(self):
        with self.limited("claude"):
            run = self.run_chain("claude", fallback="codex")
        self.assertEqual((run.agent, run.kind), ("codex", "ok"))
        self.assertIn("## Working on", run.prompt)
        self.assertEqual(run.handoff_from, run.failover[0]["run"])
        self.assertEqual(run.failover[0]["kind"], "quota")
        self.assertTrue((self.svc.store.dir(run.id) / "HANDOFF.md").exists())
        self.assertTrue(self.svc.cooldowns.is_active("claude"))
        self.assertFalse(self.svc.cooldowns.is_active("codex"))
        self.assertEqual(self.svc.status(run.id)["failover"], run.failover)

    def test_a_cooled_primary_is_skipped_and_its_model_stays_with_it(self):
        self.svc.cooldowns.mark("claude", seconds=600)
        with self.limited("claude"):
            run = self.run_chain("claude", model="opus", fallback="codex")
        self.assertEqual((run.agent, run.handoff_from), ("codex", None))
        self.assertNotEqual(run.model, "opus")
        self.assertEqual(run.failover, [{"agent": "claude", "kind": "cooldown"}])

    def test_pool_targets_keep_their_inline_model(self):
        self.svc.configure("set_pool", name="mix", targets=["claude@opus", "codex:gpt-5"])
        with self.limited("claude"):
            run = self.run_chain(None, pool="mix")
        self.assertEqual(run.agent, "codex:gpt-5")
        self.assertEqual(run.model, "gpt-5")
        self.assertTrue(self.svc.cooldowns.is_active("claude@opus"))

    def test_a_second_account_survives_the_first_ones_cooldown(self):
        self.svc.configure("set_alias", name="claude-2", harness="claude", env={"CLAUDE_CONFIG_DIR": str(self.tmp)})
        self.svc.configure("set_alias", name="sonnet", harness="claude", model="sonnet")
        self.svc.cooldowns.mark("claude", seconds=600)
        self.assertFalse(self.svc.registry.is_cooled("claude-2"))
        self.assertTrue(self.svc.registry.is_cooled("sonnet"))

    def test_every_agent_out_of_quota_ends_with_the_last_one(self):
        with self.limited("claude,codex"):
            run = self.run_chain("claude", fallback="codex")
        self.assertEqual((run.agent, run.kind), ("codex", "quota"))
        self.assertEqual(set(self.svc.cooldowns.active()), {"claude", "codex"})

    def test_an_unopened_session_restarts_with_the_same_prompt(self):
        start = self.svc.runner.start

        def closed(agent, prompt, **options):
            run = start(agent, prompt, **options)
            if agent == "codex":
                run.session_opened = False
                self.svc.store.save(run)
            return run

        with self.limited("claude,codex"), mock.patch.object(self.svc.runner, "start", side_effect=closed):
            run = self.run_chain("claude", fallback="codex,gemini")
        self.assertEqual((run.agent, run.kind), ("gemini", "ok"))
        self.assertIn("## Working on", run.prompt)
        self.assertEqual(run.handoff_from, run.failover[0]["run"])

    def test_nothing_to_run_is_a_clean_error(self):
        with self.assertRaises(ValueError):
            self.run_chain(None)


if __name__ == "__main__":
    unittest.main()
