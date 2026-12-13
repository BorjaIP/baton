from __future__ import annotations

import subprocess

from ..runs.run import Run
from . import contract
from .archive import SessionArchive

STATE_LIMIT = 4_000
TOOLS_LIMIT = 18


class Brief:
    def __init__(self, archive: SessionArchive, run: Run, next_step: str | None = None) -> None:
        self.archive = archive
        self.run = run
        self.next_step = next_step

    def text(self) -> str:
        goal = original((self.archive.prompts() or [self.run.prompt])[-1].strip())
        state = "\n".join(self.archive.answers()[-6:])[-STATE_LIMIT:]
        return contract.render(contract.metadata(self.run)) + "\n".join(
            [
                "# Handoff",
                "",
                "## Working on",
                "",
                goal or "Unknown: the previous session left no prompt.",
                "",
                f"Previous agent: `{self.run.agent}` · session `{self.run.session}` · "
                f"stopped with `{self.run.kind}` (exit {self.run.rc}).",
                "",
                "## State",
                "",
                state or "Unknown: the previous session produced no messages.",
                "",
                "## Pointers",
                "",
                *self._pointers(),
                "",
                "## Tools used",
                "",
                *[f"- {title}" for title in self.archive.tool_titles()[-TOOLS_LIMIT:]],
                "",
                "## Next",
                "",
                self.next_step
                or "Continue the last request in Working on. Do not redo what State says is done.",
                "",
            ]
        )

    def _pointers(self) -> list[str]:
        git = _git(self.run.cwd)
        lines = [f"- repo: `{self.run.cwd}`", f"- branch: `{git['branch']}`"]
        lines += [f"- commit: `{commit}`" for commit in git["commits"]]
        lines += [f"- changed: `{item}`" for item in git["changed"][:20]]
        lines += [f"- touched: `{path}`" for path in self.archive.touched_paths()[:20]]
        if self.run.usage.get("delta") is not None:
            lines.append(f"- usage: {self.run.usage['delta']} this run, {self.run.usage.get('used')} in the session")
        elif self.run.usage.get("used"):
            lines.append(f"- usage: {self.run.usage['used']} of {self.run.usage.get('size', 0)} tokens")
        if self.run.model:
            lines.append(f"- model: `{self.run.model}`")
        return lines


def original(task: str) -> str:
    text = task.strip()
    if text.startswith("---\n"):
        text = text.partition("\n---\n")[2]
    marker = "## Working on"
    if marker not in text:
        return text
    rest = text[text.rfind(marker) + len(marker):]
    stop = rest.find("\n## ")
    return (rest[:stop] if stop >= 0 else rest).strip()


def _git(cwd: str) -> dict:
    def run(*args: str) -> str:
        result = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, check=False)
        return result.stdout.strip()

    return {
        "branch": run("rev-parse", "--abbrev-ref", "HEAD") or "unknown",
        "commits": [line for line in run("log", "-3", "--oneline").splitlines() if line],
        "changed": [line for line in run("status", "--porcelain").splitlines() if line],
    }
