from __future__ import annotations

import json
import subprocess
from pathlib import Path

LIMIT_STATE = 4_000
LIMIT_TOOLS = 18


def build(archive: dict, run: dict, next_step: str | None = None) -> str:
    history = archive.get("history") or []
    prompts = _user_texts(history)
    answers = _assistant_texts(history)
    tools = _tool_titles(history)
    paths = _touched_paths(history)

    goal = prompts[-1].strip() if prompts else (run.get("prompt") or "").strip()
    state = "\n".join(answers[-6:])[-LIMIT_STATE:]
    git = _git_facts(run.get("cwd") or ".")
    usage = run.get("usage") or {}

    next_text = next_step.strip() if next_step else (
        "Continue the last request in Working on. Do not redo what State says is done."
    )

    lines = [
        "# Handoff",
        "",
        "## Working on",
        "",
        goal or "Unknown: the previous session left no prompt.",
        "",
        f"Previous agent: `{run.get('agent')}` · session `{run.get('session')}` · "
        f"stopped with `{run.get('kind') or 'error'}` (exit {run.get('rc')}).",
        "",
        "## State",
        "",
        state or "Unknown: the previous session produced no messages.",
        "",
        "## Pointers",
        "",
        f"- repo: `{run.get('cwd')}`",
        f"- branch: `{git['branch']}`",
    ]
    lines += [f"- commit: `{commit}`" for commit in git["commits"]]
    lines += [f"- changed: `{item}`" for item in git["changed"][:20]]
    lines += [f"- touched: `{path}`" for path in paths[:20]]
    if usage.get("used"):
        lines.append(f"- usage: {usage['used']} of {usage.get('size', 0)} tokens")
    if usage.get("model") or run.get("model"):
        lines.append(f"- model: `{usage.get('model') or run.get('model')}`")
    lines += [
        "",
        "## Tools used",
        "",
        *[f"- {title}" for title in tools[-LIMIT_TOOLS:]],
        "",
        "## Next",
        "",
        next_text,
        "",
    ]
    return "\n".join(lines)


def _user_texts(history: list) -> list[str]:
    texts = []
    for message in history:
        if message.get("method") != "session/prompt":
            continue
        for block in (message.get("params") or {}).get("prompt") or []:
            text = block.get("text") if isinstance(block, dict) else None
            if text:
                texts.append(text)
    return texts


def _assistant_texts(history: list) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    for message in history:
        update = (message.get("params") or {}).get("update") or {}
        if update.get("sessionUpdate") != "agent_message_chunk":
            continue
        content = update.get("content") or {}
        text = content.get("text") if isinstance(content, dict) else None
        if text:
            current.append(text)
    if current:
        chunks.append("".join(current))
    return chunks


def _tool_titles(history: list) -> list[str]:
    titles = []
    for message in history:
        update = (message.get("params") or {}).get("update") or {}
        if update.get("sessionUpdate") not in ("tool_call", "tool_call_update"):
            continue
        title = update.get("title") or update.get("kind")
        if title:
            titles.append(str(title)[:160])
    seen = []
    for title in titles:
        if title not in seen:
            seen.append(title)
    return seen


def _touched_paths(history: list) -> list[str]:
    paths: list[str] = []
    for message in history:
        update = (message.get("params") or {}).get("update") or {}
        raw = update.get("rawInput") or {}
        if isinstance(raw, dict):
            for key in ("file_path", "path", "notebook_path"):
                value = raw.get(key)
                if isinstance(value, str) and value not in paths:
                    paths.append(value)
    return paths


def _git_facts(cwd: str) -> dict:
    def git(*args: str) -> str:
        result = subprocess.run(
            ["git", "-C", cwd, *args], capture_output=True, text=True, check=False
        )
        return result.stdout.strip()

    return {
        "branch": git("rev-parse", "--abbrev-ref", "HEAD") or "unknown",
        "commits": [line for line in git("log", "-3", "--oneline").splitlines() if line],
        "changed": [line for line in git("status", "--porcelain").splitlines() if line],
    }


def load(path: Path) -> dict:
    return json.loads(path.read_text())
