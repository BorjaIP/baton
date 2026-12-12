from __future__ import annotations

import json
import time

SCHEMA = "baton.handoff/v1"

TYPES = {
    "schema": str,
    "created": str,
    "agent": str,
    "session": str,
    "run": str,
    "kind": str,
    "exit": int,
    "cwd": str,
    "tokens_used": (int, type(None)),
    "tokens_size": (int, type(None)),
    "cost": (float, int, type(None)),
    "currency": (str, type(None)),
    "model": (str, type(None)),
    "handoff_from": (str, type(None)),
}

REQUIRED = tuple(key for key in TYPES if key != "handoff_from")


def metadata(run) -> dict:
    usage = run.usage or {}
    return {
        "schema": SCHEMA,
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(run.ended or run.started)),
        "agent": run.agent,
        "session": run.session,
        "run": run.id,
        "kind": run.kind,
        "exit": int(run.rc),
        "cwd": run.cwd,
        "tokens_used": usage.get("used"),
        "tokens_size": usage.get("size"),
        "cost": usage.get("cost"),
        "currency": usage.get("currency"),
        "model": run.model,
        "handoff_from": run.handoff_from,
    }


def check(data: dict) -> dict:
    missing = [key for key in REQUIRED if key not in data]
    if missing:
        raise ValueError(f"missing handoff fields: {', '.join(missing)}")
    if data["schema"] != SCHEMA:
        raise ValueError(f"unknown handoff schema: {data['schema']}")
    for key, expected in TYPES.items():
        if key in data and not isinstance(data[key], expected):
            raise ValueError(f"{key} is {type(data[key]).__name__}")
    return data


def render(data: dict) -> str:
    check(data)
    return "---\n" + json.dumps(data, sort_keys=True, ensure_ascii=False) + "\n---\n"


def parse(text: str) -> dict:
    if not text.startswith("---\n"):
        raise ValueError("no frontmatter")
    block, _, _ = text[4:].partition("\n---\n")
    return check(json.loads(block))
