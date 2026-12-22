from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Run:
    id: str
    agent: str
    session: str
    cwd: str
    prompt: str
    started: float
    ended: float = 0.0
    rc: int = 0
    kind: str = "ok"
    reason: str | None = None
    model: str | None = None
    answer: str | None = None
    usage: dict = field(default_factory=dict)
    handoff_from: str | None = None
    harness: str | None = None
    raw_command: str | None = None
    session_opened: bool = False

    @property
    def failed(self) -> bool:
        return self.rc != 0

    def to_dict(self) -> dict:
        return asdict(self)

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n")

    @classmethod
    def load(cls, path: Path) -> "Run":
        payload = json.loads(path.read_text())
        known = cls.__dataclass_fields__
        return cls(**{key: value for key, value in payload.items() if key in known})
