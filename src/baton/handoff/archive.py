from __future__ import annotations

import json
from pathlib import Path

from .. import protocol


class SessionArchive:
    def __init__(self, history: list) -> None:
        self.history = history

    @classmethod
    def from_file(cls, path: Path) -> "SessionArchive":
        return cls(json.loads(path.read_text()).get("history") or [])

    def prompts(self) -> list[str]:
        return [text for text in map(protocol.user_text, self.history) if text]

    def answers(self) -> list[str]:
        chunks = [text for text in map(protocol.agent_text, self.history) if text]
        return ["".join(chunks)] if chunks else []

    def tool_titles(self) -> list[str]:
        titles: list[str] = []
        for title in map(protocol.tool_title, self.history):
            if title and title not in titles:
                titles.append(title)
        return titles

    def touched_paths(self) -> list[str]:
        paths: list[str] = []
        for found in map(protocol.touched_paths, self.history):
            for path in found:
                if path not in paths:
                    paths.append(path)
        return paths
