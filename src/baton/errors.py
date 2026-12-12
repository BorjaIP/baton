from __future__ import annotations

QUOTA = (
    "usage limit",
    "quota",
    "rate limit",
    "insufficient",
    "credit balance",
    "out of tokens",
)

AUTH = ("auth_required", "authentication required", "api key", "log in")

EXIT_CODES = {
    0: "ok",
    1: "error",
    3: "timeout",
    4: "no-session",
    5: "permission-denied",
    130: "interrupted",
}


def classify(rc: int, text: str) -> tuple[str, str | None]:
    lowered = (text or "").lower()
    if rc == 0:
        return "ok", None
    kind = EXIT_CODES.get(rc, "error")
    reason = None
    if any(token in lowered for token in AUTH):
        kind = "auth"
        reason = _as_reason(lowered)
    elif any(token in lowered for token in QUOTA):
        kind = "quota"
        reason = _as_reason(lowered)
    return kind, reason


def _as_reason(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        lowered = line.lower()
        if any(token in lowered for token in QUOTA + AUTH):
            return line[:300]
    return ""
