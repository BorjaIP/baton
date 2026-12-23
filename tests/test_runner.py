import json
import os
import shutil
import signal
import stat
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from baton import protocol
from baton.agents import Acpx, AcpxMissing, AgentRegistry, BatonConfig
from baton.runs import CwdMissing, RunStore, Runner
from baton.runs.events import Events

FIXTURES = Path(__file__).parent / "fixtures"


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.script = self.tmp / "fake-acpx"
        shutil.copyfile(FIXTURES / "fake_acpx.py", self.script)
        self.script.chmod(self.script.stat().st_mode | stat.S_IEXEC)
        os.environ["BATON_ACPX"] = str(self.script)
        os.environ["BATON_FAKE_ARCHIVE"] = str(FIXTURES / "session.json")
        self.store = RunStore(home=self.tmp / "home")

    def tearDown(self):
        os.environ.pop("BATON_ACPX", None)
        os.environ.pop("BATON_FAKE_ARCHIVE", None)

    def runner(self) -> Runner:
        return Runner(acpx=Acpx(), store=self.store)

    def test_records_failure_usage_answer_and_model(self):
        run = self.runner().start("claude", "do it", cwd=str(self.tmp))
        self.assertEqual(run.rc, 1)
        self.assertEqual(run.kind, "quota")
        self.assertEqual(run.answer, "done")
        self.assertEqual(run.usage["used"], 17854)
        self.assertEqual(run.model, "claude-sonnet")
        self.assertTrue((self.store.dir(run.id) / "run.json").exists())

    def test_ensures_the_session_before_prompting(self):
        calls = self.tmp / "calls.log"
        script = self.tmp / "logging-acpx"
        script.write_text("#!/bin/sh\n" + f'echo "$@" >> {calls}\n' + "exit 0\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        os.environ["BATON_ACPX"] = str(script)
        self.runner().start("claude", "do it", cwd=str(self.tmp), session="probe")
        self.assertIn("sessions ensure --name probe", calls.read_text())

    def test_a_failed_ensure_is_auth_not_no_session(self):
        os.environ["FAKE_ACPX_ENSURE_FAIL"] = "1"
        try:
            run = self.runner().start("codex", "do it", cwd=str(self.tmp))
        finally:
            os.environ.pop("FAKE_ACPX_ENSURE_FAIL", None)
        self.assertEqual(run.kind, "auth")
        self.assertIn("Authentication", run.reason or "")
        self.assertEqual(run.answer, None)
        self.assertFalse(run.session_opened)

    def test_alias_and_raw_command_resolution_sets_session_opened(self):
        calls = self.tmp / "calls.log"
        script = self.tmp / "logging-acpx"
        script.write_text("#!/bin/sh\n" + f'printf "%s\\n" "$*" >> {calls}\n' + "exit 0\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        os.environ["BATON_ACPX"] = str(script)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        agy = bin_dir / "agy"
        agy.write_text("#!/bin/sh\nexit 0\n")
        agy.chmod(agy.stat().st_mode | stat.S_IEXEC)
        registry = AgentRegistry(
            config=BatonConfig(home=self.store.home),
            search_paths=[bin_dir],
            user_home=self.tmp / "nohome",
        )
        runner = Runner(acpx=Acpx(), store=self.store, registry=registry)
        run = runner.start("hydrogen-medium", "do it", cwd=str(self.tmp), session="s1")
        self.assertTrue(run.session_opened)
        self.assertEqual(run.harness, "antigravity")
        self.assertEqual(run.model, "gemini-4-hydrogen-medium")
        self.assertIn("acp --dangerously-skip-permissions", run.raw_command or "")
        logged = calls.read_text()
        self.assertIn(f"--agent {run.raw_command} sessions ensure --name s1", logged)
        self.assertIn(f"--model gemini-4-hydrogen-medium --agent {run.raw_command} prompt -s s1 --file", logged)

    def test_multi_vendor_model_extraction_and_events_prompts(self):
        messages = [
            {"method": "session/prompt", "params": {"prompt": [{"type": "text", "text": "hello"}]}},
            {"params": {"update": {"sessionUpdate": "usage_update", "used": 5, "size": 100, "_meta": {"_codex/model": "gpt-5-codex"}}}},
            {"params": {"update": {"sessionUpdate": "usage_update", "used": 6, "size": 100, "_meta": {"_gemini/model": "gemini-2.5-pro"}}}},
            {"params": {"update": {"sessionUpdate": "usage_update", "used": 7, "size": 100, "_meta": {"_antigravity/model": "gemini-4-hydrogen-medium"}}}},
            {"params": {"update": {"sessionUpdate": "config_option_update", "configOptions": [{"id": "model", "currentValue": "claude-opus-4"}]}}},
            {"result": {"models": {"currentModelId": "result-model-id"}}},
            {"params": {"update": {"modelId": "direct-model-id"}}},
        ]
        extracted = [protocol.model_name(m) for m in messages[1:]]
        self.assertEqual(
            extracted,
            ["gpt-5-codex", "gemini-2.5-pro", "gemini-4-hydrogen-medium", "claude-opus-4", "result-model-id", "direct-model-id"],
        )
        events_path = self.tmp / "events.ndjson"
        events_path.write_text(
            "\n".join(
                [
                    json.dumps(messages[0]),
                    json.dumps({"params": {"update": {"sessionUpdate": "usage_update", "used": 12, "size": 100}}}),
                    json.dumps(messages[4]),
                ]
            )
            + "\n"
        )
        events = Events(events_path)
        self.assertEqual(events.prompts(), ["hello"])
        self.assertEqual(events.usage()["model"], "claude-opus-4")

    def test_delta_is_per_run_not_per_session(self):
        first = self.runner().start("claude", "one", cwd=str(self.tmp), session="s")
        second = self.runner().start("claude", "two", cwd=str(self.tmp), session="s")
        self.assertEqual(first.usage["delta"], 17854)
        self.assertEqual(second.usage["delta"], 0)

    def test_a_restarted_session_counter_is_the_whole_run(self):
        from baton.runs import Run
        from baton.runs.runner import _delta

        earlier = Run(id="20260101T000000-a", agent="claude", session="s", cwd="/tmp",
                      prompt="x", started=1.0, usage={"used": 20559})
        self.store.save(earlier)
        later = Run(id="20260101T000001-b", agent="claude", session="s", cwd="/tmp",
                    prompt="x", started=2.0, usage={"used": 17740})
        self.assertEqual(_delta(self.store, later), 17740)

    def test_a_failed_run_is_marked_failed(self):
        self.assertTrue(self.runner().start("claude", "do it", cwd=str(self.tmp)).failed)

    def test_a_missing_directory_is_a_clean_error(self):
        with self.assertRaises(CwdMissing) as raised:
            self.runner().start("claude", "do it", cwd=str(self.tmp / "gone"))
        self.assertIn("no such directory", str(raised.exception))
        self.assertFalse((self.store.home / "runs").exists())

    def test_a_hung_agent_is_recorded_as_a_timeout(self):
        with mock.patch.dict(os.environ, {"FAKE_ACPX_HANG": "1"}), mock.patch("baton.agents.acpx.TIMEOUT_GRACE", 0.2):
            run = self.runner().start("claude", "do it", cwd=str(self.tmp), timeout=1)
        self.assertEqual((run.rc, run.kind, run.answer), (3, "timeout", "done"))
        self.assertTrue(run.session_opened)

    def test_an_interrupt_is_recorded_so_the_run_can_be_handed_off(self):
        self.addCleanup(signal.signal, signal.SIGINT, signal.signal(signal.SIGINT, signal.default_int_handler))
        acpx = Acpx()
        timer = threading.Timer(1.5, os.kill, (os.getpid(), signal.SIGINT))
        timer.start()
        with mock.patch.dict(os.environ, {"FAKE_ACPX_HANG": "1"}):
            run = Runner(acpx=acpx, store=self.store).start("claude", "do it", cwd=str(self.tmp))
        self.assertEqual((run.rc, run.kind, run.answer), (130, "interrupted", "done"))
        self.assertEqual(self.store.load(run.id)[1].kind, "interrupted")

    def test_a_run_is_on_disk_while_the_agent_works(self):
        seen = []
        acpx = Acpx()
        with mock.patch.object(acpx, "stream", side_effect=lambda *a, **k: seen.append(self.store.load()[1]) or 0):
            Runner(acpx=acpx, store=self.store).start("claude", "do it", cwd=str(self.tmp))
        self.assertEqual((seen[0].kind, seen[0].session_opened), ("running", True))

    def test_the_answer_starts_after_the_last_prompt(self):
        def chunk(text):
            return {"params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}}

        prompt = {"method": "session/prompt", "params": {"prompt": [{"type": "text", "text": "go"}]}}
        events = self.tmp / "e.ndjson"
        events.write_text("\n".join(map(json.dumps, [chunk("Warning: config"), prompt, chunk("OK")])))
        self.assertEqual(Events(events).answer(), "OK")

    def test_words_inside_the_work_are_not_a_quota_failure(self):
        events = self.tmp / "e.ndjson"
        tool = {"params": {"update": {"sessionUpdate": "tool_call_update", "content": "raise RateLimit('quota')"}}}
        events.write_text(json.dumps(tool) + "\n")
        self.assertNotIn("quota", Events(events).failure_text())
        events.write_text(json.dumps(tool) + "\n" + json.dumps({"error": {"code": -32000, "message": "quota exceeded"}}))
        self.assertIn("quota exceeded", Events(events).failure_text())

    def test_missing_binary_is_a_clean_error(self):
        os.environ["BATON_ACPX"] = str(self.tmp / "nope")
        with self.assertRaises(AcpxMissing) as raised:
            self.runner().start("claude", "do it", cwd=str(self.tmp))
        self.assertIn("not on PATH", str(raised.exception))
        self.assertFalse((self.store.home / "runs").exists())


if __name__ == "__main__":
    unittest.main()
