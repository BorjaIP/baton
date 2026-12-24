import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from baton import VERSION

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "hermes"
FIXTURES = Path(__file__).parent / "fixtures"
LOADER = (
    "import importlib.util, sys; "
    "spec = importlib.util.spec_from_file_location('plug', sys.argv[1] + '/__init__.py', "
    "submodule_search_locations=[sys.argv[1]]); "
    "module = importlib.util.module_from_spec(spec); sys.modules['plug'] = module; "
    "spec.loader.exec_module(module); print(sorted(module.HANDLERS))"
)


def load_plugin():
    spec = importlib.util.spec_from_file_location(
        "baton_hermes_plugin", PLUGIN / "__init__.py", submodule_search_locations=[str(PLUGIN)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["baton_hermes_plugin"] = module
    spec.loader.exec_module(module)
    return module


class Context:
    def __init__(self):
        self.tools = {}

    def register_tool(self, name, toolset, schema, handler, description=""):
        self.tools[name] = (toolset, schema, handler)


class HermesPluginTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        script = self.tmp / "fake-acpx"
        shutil.copyfile(FIXTURES / "fake_acpx.py", script)
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        patched = mock.patch.dict(os.environ, {
            "BATON_ACPX": str(script),
            "BATON_HOME": str(self.tmp / "home"),
            "BATON_FAKE_ARCHIVE": str(FIXTURES / "session.json"),
            "FAKE_ACPX_QUOTA_AGENTS": "claude",
        })
        patched.start()
        self.addCleanup(patched.stop)
        self.context = Context()
        load_plugin().register(self.context)

    def call(self, tool, /, **args):
        return json.loads(self.context.tools[tool][2](args))

    def test_manifests_schemas_and_registered_tools_agree(self):
        portable = json.loads((PLUGIN / "plugin.json").read_text())
        native = (PLUGIN / "plugin.yaml").read_text()
        listed = re.search(r"provides_tools:\n((?:  - .*\n)+)", native).group(1)
        names = [line.strip("- \n") for line in listed.splitlines()]
        self.assertEqual(names, list(self.context.tools))
        self.assertEqual(portable["extensions"]["dev.borjaip.baton"]["tools"], names)
        self.assertEqual(portable["version"], VERSION)
        self.assertIn(f"\nversion: {VERSION}\n", native)
        self.assertIn(f'\nversion = "{VERSION}"\n', (ROOT / "pyproject.toml").read_text())
        for name, (toolset, schema, _) in self.context.tools.items():
            with self.subTest(tool=name):
                self.assertEqual((toolset, schema["name"]), ("baton", name))
                parameters = schema["parameters"]
                self.assertLessEqual(set(parameters.get("required", [])), set(parameters["properties"]))

    def test_run_returns_the_record_and_status_reads_it_back(self):
        reply = self.call("baton_run", agent="codex", prompt="do it", cwd=str(self.tmp), model="gpt-5")
        self.assertTrue(reply["ok"], reply)
        self.assertEqual((reply["run"]["kind"], reply["run"]["answer"], reply["run"]["model"]), ("ok", "done", "gpt-5"))
        self.assertEqual(self.call("baton_status")["run"]["id"], reply["run"]["id"])

    def test_run_fails_over_and_reports_the_cooldown(self):
        self.assertTrue(self.call("baton_configure", action="set_pool", name="both", targets=["claude", "codex"])["ok"])
        reply = self.call("baton_run", pool="both", prompt="do it", cwd=str(self.tmp))
        self.assertEqual(reply["run"]["agent"], "codex")
        self.assertEqual(reply["run"]["failover"][0]["agent"], "claude")
        report = self.call("baton_agents")["agents"]
        self.assertIn("claude", report["cooldowns"])
        self.assertEqual(report["pools"], {"both": ["claude", "codex"]})
        self.assertTrue(self.call("baton_configure", action="clear_cooldown")["ok"])
        self.assertEqual(self.call("baton_agents")["agents"]["cooldowns"], {})

    def test_handoff_is_voluntary_unless_force_is_false(self):
        first = self.call("baton_run", agent="codex", prompt="do it", cwd=str(self.tmp))["run"]["id"]
        refused = self.call("baton_handoff", to="gemini", run=first, force=False)
        self.assertFalse(refused["ok"])
        self.assertIn("succeeded", refused["error"])
        written = self.call("baton_handoff", to="gemini", run=first, no_launch=True)["run"]
        self.assertFalse(written["launched"])
        moved = self.call("baton_handoff", to="gemini", run=first)["run"]
        self.assertEqual((moved["agent"], moved["handoff_from"], moved["kind"]), ("gemini", first, "ok"))

    def test_delegate_returns_every_result_in_order(self):
        reply = self.call("baton_delegate", tasks=[
            {"agent": "codex", "prompt": "a", "cwd": str(self.tmp)},
            {"agent": "claude", "prompt": "b", "cwd": str(self.tmp)},
            {"agent": "gemini", "prompt": "c", "cwd": str(self.tmp / "gone")},
        ])
        self.assertEqual([item["kind"] for item in reply["delegation"]["results"]], ["ok", "quota", "error"])

    def test_bad_calls_are_errors_not_exceptions(self):
        for name, args in (
            ("baton_run", {"agent": "codex"}),
            ("baton_run", {"prompt": "x"}),
            ("baton_handoff", {}),
            ("baton_status", {"run": "nope"}),
            ("baton_delegate", {"tasks": []}),
            ("baton_configure", {"action": "bogus", "name": "x"}),
        ):
            with self.subTest(tool=name, args=args):
                reply = self.call(name, **args)
                self.assertFalse(reply["ok"])
                self.assertTrue(reply["error"])


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.copy = self.tmp / "plugins" / "baton"
        shutil.copytree(PLUGIN, self.copy, ignore=shutil.ignore_patterns("__pycache__"))

    def load(self, path: str):
        env = {"PATH": path, "HOME": str(self.tmp)}
        return subprocess.run([sys.executable, "-I", "-c", LOADER, str(self.copy)], env=env, capture_output=True, text=True)

    def test_a_plugin_copied_alone_finds_the_library_behind_the_cli(self):
        interpreter = self.tmp / "python3"
        interpreter.write_text(f"#!/bin/sh\necho {ROOT / 'src'}\n")
        script = self.tmp / "baton"
        script.write_text(f"#!{interpreter}\n")
        for path in (interpreter, script):
            path.chmod(path.stat().st_mode | stat.S_IEXEC)
        done = self.load(f"{self.tmp}:/usr/bin:/bin")
        self.assertIn("baton_delegate", done.stdout, done.stderr)


if __name__ == "__main__":
    unittest.main()
