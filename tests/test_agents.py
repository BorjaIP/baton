import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from baton.agents import (
    Acpx,
    AcpxMissing,
    AgentRegistry,
    BatonConfig,
    CooldownStore,
    ResolvedAgent,
)


def _make_exe(directory: Path, name: str) -> Path:
    path = directory / name
    path.write_text("#!/bin/sh\necho ok\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class ConfigAndCooldownTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_zero_config_defaults_and_baton_home(self):
        with mock.patch.dict(os.environ, {"BATON_HOME": str(self.tmp / "env-home")}):
            cfg = BatonConfig()
            self.assertEqual(cfg.home, self.tmp / "env-home")
            data = cfg.load()
            self.assertEqual(data["cooldown_seconds"], 3600)
            self.assertEqual(data["harnesses"], {})
            self.assertEqual(data["aliases"], {})
            self.assertEqual(data["pools"], {})

    def test_mutations_persist_to_config_json(self):
        cfg = BatonConfig(home=self.tmp)
        cfg.set_alias("work", "claude", model="sonnet", env={"CLAUDE_CONFIG_DIR": "/tmp/c"})
        cfg.set_pool("fast", ["work", "hydrogen-medium"])
        cfg.set_harness("gemini", binary="/opt/gemini", model="gemini-2.5-pro")
        reloaded = BatonConfig(home=self.tmp)
        self.assertEqual(reloaded.aliases["work"]["harness"], "claude")
        self.assertEqual(reloaded.pools["fast"], ["work", "hydrogen-medium"])
        self.assertEqual(reloaded.harnesses["gemini"]["binary"], "/opt/gemini")
        self.assertTrue(reloaded.remove_alias("work"))
        self.assertFalse(reloaded.remove_alias("work"))
        self.assertTrue(reloaded.remove_pool("fast"))
        self.assertFalse(reloaded.remove_pool("fast"))

    def test_cooldown_lifecycle(self):
        store = CooldownStore(home=self.tmp)
        store.mark("claude-1", seconds=120, reason="quota", now=1000.0)
        self.assertTrue(store.is_active("claude-1", now=1050.0))
        self.assertFalse(store.is_active("claude-1", now=1120.0))
        self.assertEqual(list(store.active(now=1050.0).keys()), ["claude-1"])
        self.assertEqual(store.active(now=1200.0), {})
        store.mark("codex-1", seconds=60, now=1000.0)
        store.clear("claude-1")
        self.assertFalse(store.is_active("claude-1", now=1010.0))
        self.assertTrue(store.is_active("codex-1", now=1010.0))
        store.clear()
        self.assertEqual(store.active(now=1010.0), {})


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.bin_dir = self.tmp / "bin"
        self.bin_dir.mkdir()
        self.home_dir = self.tmp / "user"
        self.home_dir.mkdir()
        self.cfg = BatonConfig(home=self.tmp / "baton")
        self.cooldowns = CooldownStore(home=self.tmp / "baton")

    def _registry(self) -> AgentRegistry:
        return AgentRegistry(
            config=self.cfg,
            cooldowns=self.cooldowns,
            search_paths=[self.bin_dir],
            user_home=self.home_dir,
        )

    def test_antigravity_always_uses_raw_command_and_approve_flag(self):
        agy = _make_exe(self.bin_dir, "agy")
        reg = self._registry()
        agent = reg.resolve("hydrogen-medium")
        self.assertIsInstance(agent, ResolvedAgent)
        self.assertEqual(agent.harness, "antigravity")
        self.assertEqual(agent.model, "gemini-4-hydrogen-medium")
        self.assertTrue(agent.installed)
        self.assertEqual(agent.binary, str(agy))
        self.assertEqual(agent.raw_command, f"{agy} acp --dangerously-skip-permissions")
        readonly = reg.resolve("agy", approve=False)
        self.assertEqual(readonly.raw_command, f"{agy} acp")

    def test_builtin_aliases_and_model_precedence(self):
        _make_exe(self.bin_dir, "agy")
        reg = self._registry()
        expected = {
            "agy": ("antigravity", None),
            "hydrogen-medium": ("antigravity", "gemini-4-hydrogen-medium"),
            "agy-hydrogen": ("antigravity", "gemini-4-hydrogen-medium"),
            "hydrogen-high": ("antigravity", "gemini-4-hydrogen-high"),
            "neon-medium": ("antigravity", "gemini-4-neon-medium"),
            "agy-neon": ("antigravity", "gemini-4-neon-medium"),
            "carbon-medium": ("antigravity", "gemini-4-carbon-medium"),
            "agy-carbon": ("antigravity", "gemini-4-carbon-medium"),
            "cursor-agent": ("cursor", None),
        }
        for name, (harness, model) in expected.items():
            resolved = reg.resolve(name)
            self.assertEqual(resolved.harness, harness)
            self.assertEqual(resolved.model, model)
        self.assertEqual(reg.resolve("hydrogen-medium@custom-1").model, "custom-1")
        self.assertEqual(reg.resolve("hydrogen-medium:custom-2").model, "custom-2")
        self.assertEqual(reg.resolve("hydrogen-medium:custom-2", model="override").model, "override")

    def test_autodiscovers_directories_only_and_builds_env_commands(self):
        _make_exe(self.bin_dir, "claude")
        _make_exe(self.bin_dir, "codex")
        _make_exe(self.bin_dir, "gemini")
        _make_exe(self.bin_dir, "agent")
        _make_exe(self.bin_dir, "agy")
        (self.home_dir / ".claude.json").write_text("{}")
        (self.home_dir / ".claude-work").mkdir()
        (self.home_dir / ".codex-2").mkdir()
        (self.home_dir / ".gemini-pro").mkdir()
        (self.home_dir / ".cursor-team").mkdir()
        (self.home_dir / ".antigravity-alt").mkdir()
        reg = self._registry()
        aliases = {a.name: a for a in reg.list_aliases()}
        self.assertNotIn("claude.json", aliases)
        c_work = aliases["claude-work"]
        self.assertEqual(c_work.env, {"CLAUDE_CONFIG_DIR": str(self.home_dir / ".claude-work")})
        self.assertIn("npx -y --package=@agentclientprotocol/claude-agent-acp@^0.100.0 -- claude-agent-acp", c_work.raw_command)
        self.assertEqual(reg.resolve("claude").raw_command, None)
        x_two = aliases["codex-2"]
        self.assertEqual(x_two.env, {"CODEX_HOME": str(self.home_dir / ".codex-2")})
        self.assertIn("npx -y --package=@agentclientprotocol/codex-acp@^2.14.1 -- codex-acp", x_two.raw_command)
        self.assertEqual(reg.resolve("codex").raw_command, None)
        g_pro = aliases["gemini-pro"]
        self.assertEqual(g_pro.env, {"GEMINI_CLI_HOME": str(self.home_dir / ".gemini-pro")})
        self.assertIn("--acp", g_pro.raw_command)
        cur_team = aliases["cursor-team"]
        self.assertEqual(cur_team.env, {"CURSOR_CONFIG_DIR": str(self.home_dir / ".cursor-team")})
        self.assertIn("agent acp", cur_team.raw_command)
        agy_alt = aliases["agy-alt"]
        self.assertIn(f"--app-data-dir {self.home_dir / '.antigravity-alt'}", agy_alt.raw_command)

    def test_cursor_and_gemini_stock_vs_raw_command(self):
        cursor_bin = _make_exe(self.bin_dir, "cursor-agent")
        gemini_bin = _make_exe(self.bin_dir, "gemini")
        reg = self._registry()
        with mock.patch.object(shutil, "which", return_value=str(cursor_bin)):
            self.assertIsNone(reg.resolve("cursor").raw_command)
        with mock.patch.object(shutil, "which", return_value=None):
            self.assertEqual(reg.resolve("cursor").raw_command, f"{cursor_bin} acp")
            self.assertEqual(reg.resolve("gemini").raw_command, f"{gemini_bin} --acp")
        with mock.patch.object(shutil, "which", return_value=str(gemini_bin)):
            self.assertIsNone(reg.resolve("gemini").raw_command)

    def test_passthrough_and_pool_resolution_with_cooldowns(self):
        _make_exe(self.bin_dir, "claude")
        _make_exe(self.bin_dir, "codex")
        reg = self._registry()
        unknown = reg.resolve("custom-agent:m1")
        self.assertEqual(unknown.harness, "custom-agent")
        self.assertEqual(unknown.model, "m1")
        self.assertIsNone(unknown.raw_command)
        self.assertEqual(unknown.source, "passthrough")
        self.cfg.set_pool("primary", ["claude", "codex"])
        self.cooldowns.mark("claude", seconds=300)
        active = reg.resolve_pool("primary")
        self.assertEqual([a.name for a in active], ["codex"])
        all_pool = reg.resolve_pool("primary", include_cooled=True)
        self.assertEqual([a.name for a in all_pool], ["claude", "codex"])
        auto_pool = reg.resolve_pool("auto")
        self.assertEqual([a.name for a in auto_pool], ["codex"])
        csv_pool = reg.resolve_pool("codex,hydrogen-medium")
        self.assertEqual([a.name for a in csv_pool], ["codex", "hydrogen-medium"])
        self.assertEqual(len(reg.list_harnesses()), 10)

    def test_an_env_alias_starts_the_acp_entry_point_of_every_harness(self):
        expected = {
            "pi": "-- pi-acp", "opencode": "opencode acp", "copilot": "copilot --acp --stdio",
            "droid": "droid exec --output-format acp", "kiro": "kiro-cli-chat acp",
        }
        for harness, command in expected.items():
            with self.subTest(harness=harness):
                self.assertIsNone(self._registry().resolve(harness).raw_command)
                self.cfg.set_alias("mine", harness, env={"A": "1"})
                raw = self._registry().resolve("mine").raw_command
                self.assertTrue(raw.startswith("env A=1 "), raw)
                self.assertTrue(raw.endswith(command), raw)


class AcpxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_missing_binary_raises_acpx_missing(self):
        acpx = Acpx(binary=str(self.tmp / "nope"))
        with self.assertRaises(AcpxMissing) as raised:
            acpx.require()
        self.assertIn("not on PATH", str(raised.exception))

    def test_fallback_acpx_paths_when_not_on_path(self):
        fake = _make_exe(self.tmp, "acpx")
        with mock.patch.object(shutil, "which", return_value=None):
            with mock.patch("baton.agents.acpx.FALLBACK_ACPX_PATHS", (fake,)):
                res = Acpx().call(["--version"], cwd=str(self.tmp))
                self.assertEqual(res.returncode, 0)

    def test_prompt_args_and_raw_command_sessions(self):
        acpx = Acpx()
        stock = acpx.prompt_args("claude", "s1", "/tmp/p.md", approve=True, model="sonnet")
        self.assertEqual(
            stock,
            ["--format", "json", "--json-strict", "--approve-all", "--model", "sonnet", "claude", "prompt", "-s", "s1", "--file", "/tmp/p.md"],
        )
        raw = acpx.prompt_args("antigravity", "s2", "/tmp/p.md", approve=False, raw_command="agy acp", model="gemini-4-hydrogen-medium")
        self.assertEqual(
            raw,
            ["--format", "json", "--json-strict", "--approve-reads", "--model", "gemini-4-hydrogen-medium", "--agent", "agy acp", "prompt", "-s", "s2", "--file", "/tmp/p.md"],
        )

    def test_a_silent_acpx_call_is_a_timeout_result(self):
        script = self.tmp / "slow"
        script.write_text("#!/bin/sh\nexec sleep 20\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        done = Acpx(binary=str(script)).call(["sessions", "close", "s"], cwd=str(self.tmp), timeout=0.3)
        self.assertEqual(done.returncode, 3)
        self.assertIn("no answer", done.stderr)

    def test_ensure_close_export_pass_raw_command_and_env(self):
        calls = self.tmp / "calls.log"
        script = self.tmp / "fake-acpx"
        script.write_text(f"#!/bin/sh\necho \"$TEST_VAR|$*\" >> {calls}\nexit 0\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        acpx = Acpx(binary=str(script))
        acpx.ensure("antigravity", str(self.tmp), "s1", raw_command="agy acp", env={"TEST_VAR": "v1"})
        acpx.export("antigravity", str(self.tmp), "s1", self.tmp / "out.json", raw_command="agy acp", env={"TEST_VAR": "v2"})
        rc = acpx.close("antigravity", str(self.tmp), "s1", raw_command="agy acp", env={"TEST_VAR": "v3"})
        self.assertEqual(rc, 0)
        lines = calls.read_text().splitlines()
        self.assertEqual(lines[0], "v1|--agent agy acp sessions ensure --name s1")
        self.assertEqual(lines[1], f"v2|--agent agy acp sessions export s1 --output {self.tmp / 'out.json'}")
        self.assertEqual(lines[2], "v3|--agent agy acp sessions close s1")


if __name__ == "__main__":
    unittest.main()
