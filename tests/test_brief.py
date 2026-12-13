import json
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
