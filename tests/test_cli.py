import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from baton import cli
from baton.runs import Run, RunStore
from baton.service import HandoffError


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

    def test_run_with_fallback_and_json(self):
        fake_run = Run(id="r1", agent="claude", session="s1", cwd=".", prompt="hi", started=1.0, rc=0, kind="ok")
        buf = io.StringIO()
        with mock.patch.object(cli, "_service") as svc_fn, mock.patch("sys.stdout", buf):
            svc_fn.return_value.run.return_value = fake_run
            rc = cli.main(["run", "claude", "--text", "hi", "--fallback", "codex", "--pool", "p1", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["id"], "r1")
        _, kwargs = svc_fn.return_value.run.call_args
        self.assertEqual(kwargs["fallback"], "codex")
        self.assertEqual(kwargs["pool"], "p1")

    def test_handoff_flags_and_error_code(self):
        with mock.patch.object(cli, "_service") as svc_fn, mock.patch("sys.stderr", io.StringIO()):
            svc_fn.return_value.handoff.side_effect = HandoffError("nope", code=4)
            rc = cli.main(["handoff", "--to", "codex", "--model", "m1", "--timeout", "12", "--no-approve", "--json"])
        self.assertEqual(rc, 4)
        _, kwargs = svc_fn.return_value.handoff.call_args
        self.assertEqual(kwargs["model"], "m1")
        self.assertEqual(kwargs["timeout"], 12.0)
        self.assertIsNone(kwargs["approve"])

    def test_delegate_items_and_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "spec.json"
            spec.write_text(json.dumps([{"agent": "claude", "prompt": "p1"}]))
            buf = io.StringIO()
            with mock.patch.object(cli, "_service") as svc_fn, mock.patch("sys.stdout", buf):
                svc_fn.return_value.delegate.return_value = {"ok": True, "total": 1, "succeeded": 1, "failed": 0, "duration_s": 0.1, "results": []}
                rc = cli.main(["delegate", "--spec", str(spec), "--max-workers", "2", "--isolate", "worktree", "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])

        with mock.patch.object(cli, "_service") as svc_fn, mock.patch("sys.stdout", io.StringIO()):
            svc_fn.return_value.delegate.return_value = {"ok": True, "total": 1, "succeeded": 1, "failed": 0, "duration_s": 0.1, "results": [{"name": "task-1", "agent": "codex", "ok": True}]}
            rc = cli.main(["delegate", "--item", "codex::hello"])
        self.assertEqual(rc, 0)
        tasks_arg = svc_fn.return_value.delegate.call_args.args[0]
        self.assertEqual(tasks_arg[0]["agent"], "codex")
        self.assertEqual(tasks_arg[0]["prompt"], "hello")

    def test_agents_alias_and_pool_commands(self):
        with mock.patch.object(cli, "_service") as svc_fn, mock.patch("sys.stdout", io.StringIO()):
            svc_fn.return_value.agents.return_value = {"harnesses": [], "aliases": [], "pools": {}}
            svc_fn.return_value.configure.return_value = {"alias": {}}
            self.assertEqual(cli.main(["agents", "--json"]), 0)
            self.assertEqual(cli.main(["alias", "list", "--json"]), 0)
            self.assertEqual(cli.main(["alias", "set", "a1", "claude", "--model", "m", "--env", "K=V"]), 0)
            _, kwargs = svc_fn.return_value.configure.call_args
            self.assertEqual(kwargs["env"], {"K": "V"})
            self.assertIsNone(kwargs["command"])
            svc_fn.return_value.configure.return_value = {"removed": True}
            self.assertEqual(cli.main(["alias", "rm", "a1"]), 0)
            self.assertEqual(cli.main(["pool", "list", "--json"]), 0)
            self.assertEqual(cli.main(["pool", "set", "p1", "claude", "codex"]), 0)
            self.assertEqual(cli.main(["pool", "rm", "p1"]), 0)
            self.assertEqual(cli.main(["pool", "clear-cooldown", "claude"]), 0)

    def test_alias_set_rejects_a_malformed_env_and_takes_a_raw_command(self):
        errors = io.StringIO()
        with mock.patch.object(cli, "_service") as svc_fn, mock.patch("sys.stderr", errors), mock.patch("sys.stdout", io.StringIO()):
            svc_fn.return_value.configure.return_value = {}
            self.assertEqual(cli.main(["alias", "set", "a1", "claude", "--env", "BROKEN"]), 1)
            self.assertEqual(cli.main(["alias", "set", "a1", "claude", "--command", "my-acp --stdio"]), 0)
        self.assertIn("KEY=VALUE", errors.getvalue())
        self.assertEqual(svc_fn.return_value.configure.call_args.kwargs["command"], "my-acp --stdio")

    def test_delegate_agents_share_a_prompt_and_spec_tasks_inherit_flags(self):
        done = {"ok": True, "total": 0, "succeeded": 0, "failed": 0, "duration_s": 0.0, "results": []}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cli, "_service") as svc_fn, mock.patch("sys.stdout", io.StringIO()):
            svc_fn.return_value.delegate.return_value = done
            cli.main(["delegate", "--agents", "claude, codex", "--text", "review", "--timeout", "9"])
            shared = svc_fn.return_value.delegate.call_args.args[0]
            spec = Path(tmp) / "spec.json"
            spec.write_text(json.dumps({"tasks": [{"agent": "pi", "prompt": "p", "timeout": 3}, {"agent": "pi", "prompt": "q"}]}))
            cli.main(["delegate", "--spec", str(spec), "--cwd", tmp, "--timeout", "9"])
            listed = svc_fn.return_value.delegate.call_args.args[0]
        self.assertEqual([(t["agent"], t["prompt"], t["timeout"]) for t in shared], [("claude", "review", 9.0), ("codex", "review", 9.0)])
        self.assertEqual([t["timeout"] for t in listed], [3, 9.0])
        self.assertEqual(listed[0]["cwd"], tmp)

    def test_bad_input_is_a_message_not_a_traceback(self):
        errors = io.StringIO()
        with mock.patch("sys.stderr", errors):
            self.assertEqual(cli.main(["delegate", "--item", "codex"]), 1)
            self.assertEqual(cli.main(["delegate", "--spec", "/nope/spec.json"]), 1)
        self.assertIn("AGENT::PROMPT", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
