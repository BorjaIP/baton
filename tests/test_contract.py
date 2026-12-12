import json
import unittest

from baton.handoff import contract
from baton.runs import Run

SCHEMA_FILE = __import__("pathlib").Path(__file__).resolve().parent.parent / "docs" / "handoff.schema.json"


def run() -> Run:
    return Run(id="r1", agent="claude", session="baton", cwd="/tmp", prompt="p", started=0.0,
               ended=0.0, rc=1, kind="quota", model="m", usage={"used": 5, "size": 10, "cost": 0.1,
                                                               "currency": "USD"})


class ContractTest(unittest.TestCase):
    def test_published_schema_and_code_agree(self):
        schema = json.loads(SCHEMA_FILE.read_text())
        self.assertEqual(schema["required"], list(contract.REQUIRED))
        self.assertEqual(set(schema["properties"]), set(contract.REQUIRED))

    def test_render_then_parse(self):
        text = contract.render(contract.metadata(run()))
        self.assertTrue(text.startswith("---\n{"))
        self.assertEqual(contract.parse(text)["agent"], "claude")

    def test_older_document_without_handoff_from_still_parses(self):
        data = contract.metadata(run())
        data.pop("handoff_from", None)
        self.assertEqual(contract.parse(contract.render(data))["agent"], "claude")

    def test_wrong_type_is_refused(self):
        with self.assertRaises(ValueError):
            contract.check(dict(contract.metadata(run()), exit="zero"))

    def test_missing_field_is_refused(self):
        data = contract.metadata(run())
        data.pop("cwd")
        with self.assertRaises(ValueError) as raised:
            contract.render(data)
        self.assertIn("cwd", str(raised.exception))

    def test_unknown_schema_is_refused(self):
        data = dict(contract.metadata(run()), schema="baton.handoff/v2")
        with self.assertRaises(ValueError):
            contract.check(data)

    def test_brief_carries_the_frontmatter(self):
        from baton.handoff import Brief, SessionArchive
        from pathlib import Path
        archive = SessionArchive.from_file(Path(__file__).parent / "fixtures" / "session.json")
        text = Brief(archive, run()).text()
        self.assertEqual(contract.parse(text)["run"], "r1")
        self.assertIn("## Working on", text)


if __name__ == "__main__":
    unittest.main()
