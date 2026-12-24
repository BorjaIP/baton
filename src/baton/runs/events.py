from __future__ import annotations

import json
from pathlib import Path

from .. import protocol

ANSWER_TAIL = 400


class Events:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.messages = self._read()

    def _read(self) -> list[dict]:
        if not self.path.exists():
            return []
        messages = []
        for line in self.path.read_text(errors="replace").splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                messages.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return messages

    def prompts(self) -> list[str]:
        return [text for text in map(protocol.user_text, self.messages) if text]

    def answer(self) -> str | None:
        turns = [index for index, message in enumerate(self.messages) if protocol.user_text(message)]
        turn = self.messages[turns[-1]:] if turns else self.messages
        chunks = [text for text in map(protocol.agent_text, turn) if text]
        joined = "".join(chunks).strip()
        return joined or None

    def failure_text(self) -> str:
        errors = [json.dumps(message) for message in self.messages if message.get("error")]
        return "\n".join([*errors, (self.answer() or "")[-ANSWER_TAIL:]])

    def model(self) -> str | None:
        found: str | None = None
        for name in map(protocol.model_name, self.messages):
            if name:
                found = name
        return found

    def usage(self) -> dict:
        merged: dict = {}
        for data in map(protocol.usage, self.messages):
            if data:
                merged.update({key: value for key, value in data.items() if value is not None})
        if "model" not in merged:
            model = self.model()
            if model:
                merged["model"] = model
        return merged

    def tool_titles(self) -> list[str]:
        titles: list[str] = []
        for title in map(protocol.tool_title, self.messages):
            if title and title not in titles:
                titles.append(title)
        return titles

    def touched_paths(self) -> list[str]:
        paths: list[str] = []
        for found in map(protocol.touched_paths, self.messages):
            for path in found:
                if path not in paths:
                    paths.append(path)
        return paths
