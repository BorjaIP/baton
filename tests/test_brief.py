import json
import tempfile
import unittest
from pathlib import Path

from baton.handoff import Brief, SessionArchive
from baton.runs import Run

FIXTURE = Path(__file__).parent / "fixtures" / "session.json"


def run() -> Run:
    return Run(id="r1", agent="claude", session="baton", cwd="/tmp", prompt="refactor the parser",
               started=0.0, rc=1, kind="quota", model="claude-sonnet", usage={"used": 10, "size": 100})


class BriefTest(unittest.TestCase):
    def setUp(self):
        self.archive = SessionArchive.from_file(FIXTURE)

    def test_sections_and_goal(self):
        text = Brief(self.archive, run()).text()
        for heading in ("## Working on", "## State", "## Pointers", "## Tools used", "## Next"):
            self.assertIn(heading, text)
        self.assertIn("refactor the parser", text)
        self.assertIn("quota", text)

    def test_tools_paths_and_usage(self):
        text = Brief(self.archive, run()).text()
        self.assertIn("touched: `/repo/src/parser.py`", text)
        self.assertIn("- Edit src/parser.py", text)
        self.assertIn("- usage: 10 of 100 tokens", text)
        self.assertIn("- model: `claude-sonnet`", text)

    def test_next_step_can_be_given(self):
        self.assertIn("Run the failing test", Brief(self.archive, run(), "Run the failing test").text())

    def test_state_is_capped_at_the_tail(self):
        archive = json.loads(FIXTURE.read_text())
        archive["history"].append({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "x" * 9000}}}})
        holder = Path("/tmp/baton-fixture-long.json")
        holder.write_text(json.dumps(archive))
        text = Brief(SessionArchive.from_file(holder), run()).text()
        self.assertLess(text.count("x"), 4100)

    def test_from_events_and_fallback_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            events_path = Path(tmp) / "events.ndjson"
            lines = [
                json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
                    "sessionUpdate": "tool_call", "title": "Read src/app.py",
                    "rawInput": {"file_path": "/repo/src/app.py"}}}}),
                "not-json",
                json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
                    "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "partial"}}}}),
            ]
            events_path.write_text("\n".join(lines) + "\n")
            archive = SessionArchive.from_events(events_path, fallback_prompt="initial task")
            self.assertEqual(archive.prompts(), ["initial task"])
            self.assertEqual(archive.answers(), ["partial"])
            self.assertEqual(archive.tool_titles(), ["Read src/app.py"])
            self.assertEqual(archive.touched_paths(), ["/repo/src/app.py"])

    def test_multi_turn_working_on_preserves_initial_and_latest_turn(self):
        history = [
            {"jsonrpc": "2.0", "method": "session/prompt", "params": {"prompt": [{"type": "text", "text": "Build feature X"}]}},
            {"jsonrpc": "2.0", "method": "session/prompt", "params": {"prompt": [{"type": "text", "text": "Build feature X"}]}},
            {"jsonrpc": "2.0", "method": "session/prompt", "params": {"prompt": [{"type": "text", "text": "Fix edge case Y"}]}},
        ]
        text = Brief(SessionArchive(history), run()).text()
        self.assertIn("Build feature X\n\nLatest turn:\n\nFix edge case Y", text)

    def test_mid_tool_crash_falls_back_to_run_answer_or_tool_summary(self):
        tool_only = SessionArchive([
            {"jsonrpc": "2.0", "method": "session/prompt", "params": {"prompt": [{"type": "text", "text": "task"}]}},
            {"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
                "sessionUpdate": "tool_call", "title": "Edit src/main.py",
                "rawInput": {"file_path": "/repo/src/main.py"}}}},
        ])
        with_run_answer = run()
        with_run_answer.answer = "captured from run"
        self.assertIn("captured from run", Brief(tool_only, with_run_answer).text())

        without_answer = Brief(tool_only, run()).text()
        self.assertNotIn("Unknown: the previous session produced no messages.", without_answer)
        self.assertIn("Edit src/main.py", without_answer)
        self.assertIn("/repo/src/main.py", without_answer)

    def test_a_second_hop_keeps_only_the_goal_and_drops_text_before_the_prompt(self):
        first = Brief(SessionArchive([]), run()).text() + "\nRead the handoff above and continue the task."

        def chunk(text):
            return {"params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}}

        history = [chunk("Warning: config"), {"method": "session/prompt", "params": {"prompt": [{"type": "text", "text": first}]}}, chunk("half way")]
        text = Brief(SessionArchive(history), run()).text()
        self.assertEqual(text.count("Previous agent:"), 1)
        self.assertEqual(text.count("refactor the parser"), 1)
        self.assertNotIn("Warning: config", text)
        self.assertIn("half way", text)

    def test_tool_titles_stay_on_one_line_and_every_vendor_reports_its_paths(self):
        def tool(**fields):
            return {"params": {"update": {"sessionUpdate": "tool_call", **fields}}}

        archive = SessionArchive([
            tool(title="cat > a.py <<EOF\n## Next\nx", rawInput={"command": "cat"}),
            tool(title="Editing files", kind="edit", content=[{"type": "diff", "path": "/repo/b.py", "newText": ""}]),
            tool(title="Edit", locations=[{"path": "/repo/c.py"}], rawInput={"path": "/repo/c.py"}),
        ])
        self.assertEqual(archive.tool_titles()[0], "cat > a.py <<EOF ## Next x")
        self.assertEqual(archive.touched_paths(), ["/repo/b.py", "/repo/c.py"])


class OriginalTest(unittest.TestCase):
    def test_a_previous_handoff_is_flattened_to_its_goal(self):
        from baton.handoff.brief import original

        inner = '---\n{"schema": "baton.handoff/v1"}\n---\n# Handoff\n\n## Working on\n\nDi solo H1\n\n## Next\n\ngo\n'
        outer = '---\n{"schema": "baton.handoff/v1"}\n---\n# Handoff\n\n## Working on\n\n' + inner + '\n\n## Next\n\ngo\n'
        self.assertEqual(original(outer), "Di solo H1")

    def test_plain_text_is_untouched(self):
        from baton.handoff.brief import original

        self.assertEqual(original("fix the parser"), "fix the parser")


if __name__ == "__main__":
    unittest.main()
