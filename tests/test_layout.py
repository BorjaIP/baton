import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = ("src", "hermes", "tests")
ALLOWED = ("src", "hermes", "tests", "scripts")


class LayoutTest(unittest.TestCase):
    def python_files(self):
        for name in CODE:
            yield from (ROOT / name).rglob("*.py")

    def test_no_file_over_300_lines(self):
        for path in self.python_files():
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertLessEqual(len(path.read_text().splitlines()), 300)

    def test_no_python_outside_the_code_folders(self):
        for path in ROOT.rglob("*.py"):
            top = path.relative_to(ROOT).parts[0]
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertIn(top, ALLOWED)

    def test_no_comments(self):
        allowed = ("#!", "# noqa", "# type:", "# fmt:", "# isort:")
        for path in self.python_files():
            for number, line in enumerate(path.read_text().splitlines(), 1):
                stripped = line.strip()
                if not stripped.startswith("#"):
                    continue
                with self.subTest(path=f"{path.relative_to(ROOT)}:{number}"):
                    self.assertTrue(stripped.startswith(allowed), stripped)


if __name__ == "__main__":
    unittest.main()
