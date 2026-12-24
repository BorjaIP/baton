import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = ("src", "hermes", "tests")
ALLOWED = ("src", "hermes", "tests")
PACKAGE = ROOT / "src"


def imported_from(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    package = path.parent.relative_to(PACKAGE)
    targets = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                parts = list(package.parts)
                depth = node.level - 1
                base = parts[: len(parts) - depth] if depth else parts
                module = (node.module or "").split(".")[0]
                targets.add("src/" + "/".join(base + [module] if module else base))
            elif node.module:
                targets.add("src/" + node.module.replace(".", "/"))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                targets.add("src/" + alias.name.replace(".", "/"))
    return targets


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

    def test_forbidden_imports(self):
        rules = json.loads((ROOT / "repo-rules.json").read_text())["forbid"]
        for rule in rules:
            for path in (ROOT / rule["from"]).rglob("*.py"):
                for target in imported_from(path):
                    with self.subTest(path=str(path.relative_to(ROOT)), target=target):
                        self.assertFalse(target.startswith(rule["to"]), f"{rule['from']} must not import {rule['to']}")

    def test_no_module_docstrings(self):
        for path in self.python_files():
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertIsNone(ast.get_docstring(ast.parse(path.read_text())))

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
