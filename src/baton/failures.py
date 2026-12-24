from __future__ import annotations

import json
from dataclasses import dataclass

QUOTA = (
    "usage limit",
    "quota",
    "rate limit",
    "insufficient",
    "credit balance",
    "out of tokens",
    "resource_exhausted",
    "resource exhausted",
    "too many requests",
    "hit your limit",
    "spend limit",
    "status 429",
    "code 429",
    "http 429",
)
AUTH = (
    "auth_required",
    "authentication required",
    "invalid api key",
    "missing api key",
    "unauthorized",
    "not logged in",
    "please log in",
    "login required",
)
CERTAIN_EXITS = (3, 5, 130)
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
        if any(token in text for token in QUOTA):
            return cls("quota", _line(output, QUOTA))
        if any(token in text for token in AUTH):
            return cls("auth", _line(output, AUTH))
        return cls(EXITS.get(rc, "error"))


def last_message(output: str) -> str | None:
    lines = [line.strip() for line in (output or "").splitlines() if line.strip()]
    for line in reversed(lines):
        try:
            error = json.loads(line).get("error")
        except (ValueError, AttributeError):
            continue
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])[:300]
    plain = [line for line in lines if not line.startswith("{")]
    return plain[-1][:300] if plain else None


def _line(output: str, tokens: tuple[str, ...]) -> str:
    for line in (output or "").splitlines():
        stripped = line.strip()
        if stripped and any(token in stripped.lower() for token in tokens):
            return last_message(stripped) or stripped[:300]
    return ""
