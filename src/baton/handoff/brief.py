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
        goal = self._goal()
        state = self._state()
        return contract.render(contract.metadata(self.run)) + "\n".join(
            [
                "# Handoff",
                "",
                "## Working on",
                "",
                goal,
                "",
                f"Previous agent: `{self.run.agent}` · session `{self.run.session}` · "
                f"stopped with `{self.run.kind}` (exit {self.run.rc}).",
                "",
                "## State",
                "",
                state,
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

    def _goal(self) -> str:
        cleaned: list[str] = []
        for item in self.archive.prompts():
            text = original(item)
            if text and text not in cleaned:
                cleaned.append(text)
        if not cleaned and self.run.prompt:
            text = original(self.run.prompt)
            if text:
                cleaned.append(text)
        if not cleaned:
            return "Unknown: the previous session left no prompt."
        if len(cleaned) == 1:
            return cleaned[0]
        return f"{cleaned[0]}\n\nLatest turn:\n\n{cleaned[-1]}"

    def _state(self) -> str:
        answers = self.archive.answers()
        state = "\n".join(answers[-6:])[-STATE_LIMIT:] if answers else ""
        if state:
            return state
        if self.run.answer:
            return self.run.answer[-STATE_LIMIT:]
        tools = self.archive.tool_titles()
        paths = self.archive.touched_paths()
        if tools or paths:
            parts = ["Interrupted during tool execution before producing an assistant message."]
            if tools:
                parts.append("Recent tools: " + ", ".join(tools[-5:]))
            if paths:
                parts.append("Touched paths: " + ", ".join(paths[:10]))
            return " ".join(parts)
        return "Unknown: the previous session produced no messages."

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
    stops = [at for at in (rest.find("\n## "), rest.find("\nPrevious agent: `")) if at >= 0]
    return rest[:min(stops, default=len(rest))].strip()


def _git(cwd: str) -> dict:
    def run(*args: str) -> str:
        result = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, check=False)
        return result.stdout.strip()

    return {
        "branch": run("rev-parse", "--abbrev-ref", "HEAD") or "unknown",
        "commits": [line for line in run("log", "-3", "--oneline").splitlines() if line],
        "changed": [line for line in run("status", "--porcelain").splitlines() if line],
    }
