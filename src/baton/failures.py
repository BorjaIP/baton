from __future__ import annotations

from dataclasses import dataclass

QUOTA = ("usage limit", "quota", "rate limit", "insufficient", "credit balance", "out of tokens")
AUTH = ("auth_required", "authentication required", "api key", "log in")
EXITS = {0: "ok", 1: "error", 3: "timeout", 4: "no-session", 5: "permission-denied", 130: "interrupted"}


@dataclass
class Failure:
    kind: str
    reason: str | None = None

    @classmethod
    def classify(cls, rc: int, output: str) -> "Failure":
        if rc == 0:
            return cls("ok")
        text = (output or "").lower()
        if any(token in text for token in AUTH):
            return cls("auth", _line(output, AUTH))
        if any(token in text for token in QUOTA):
            return cls("quota", _line(output, QUOTA))
        return cls(EXITS.get(rc, "error"))


def _line(output: str, tokens: tuple[str, ...]) -> str:
    for line in (output or "").splitlines():
        stripped = line.strip()
        if stripped and any(token in stripped.lower() for token in tokens):
            return stripped[:300]
    return ""
