import json
import unittest
from pathlib import Path

from baton import handoff

FIXTURE = Path(__file__).parent / "fixtures" / "session.json"
RUN = {
    "agent": "claude",
    "session": "baton",
    "cwd": "/tmp",
    "rc": 1,
    "kind": "quota",
    "prompt": "refactor the parser",
    "usage": {"used": 17854, "size": 1000000, "model": "claude-sonnet"},
}


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.archive = json.loads(FIXTURE.read_text())

    def test_sections_and_goal(self):
        text = handoff.build(self.archive, RUN)
        for heading in ("## Working on", "## State", "## Pointers", "## Next"):
            self.assertIn(heading, text)
        self.assertIn("refactor the parser", text)
        self.assertIn("quota", text)

    def test_tools_and_paths_are_listed(self):
        text = handoff.build(self.archive, RUN)
        self.assertIn("touched: `/repo/src/parser.py`", text)
        self.assertIn("Edit", text)

    def test_next_step_can_be_given(self):
        text = handoff.build(self.archive, RUN, "Run the failing test")
        self.assertIn("Run the failing test", text)

    def test_gap_at_the_tail_is_cut(self):
        archive = json.loads(FIXTURE.read_text())
        long = "x" * 9000
        archive["history"].append(
            {"jsonrpc": "2.0", "method": "session/update",
             "params": {"update": {"sessionUpdate": "agent_message_chunk",
                                   "content": {"type": "text", "text": long}}}}
        )
        text = handoff.build(archive, RUN)
        self.assertLess(text.count("x"), 4100)


if __name__ == "__main__":
    unittest.main()
