from __future__ import annotations

from typing import Any

Message = dict[str, Any]


def user_text(message: Message) -> str | None:
    if message.get("method") != "session/prompt":
        return None
    for block in (message.get("params") or {}).get("prompt") or []:
        text = block.get("text") if isinstance(block, dict) else None
        if text:
            return text
    return None


def agent_text(message: Message) -> str | None:
    update = _update(message)
    if update.get("sessionUpdate") != "agent_message_chunk":
        return None
    content = update.get("content") or {}
    return content.get("text") if isinstance(content, dict) else None


def tool_title(message: Message) -> str | None:
    update = _update(message)
    if update.get("sessionUpdate") not in ("tool_call", "tool_call_update"):
        return None
    title = update.get("title") or update.get("kind")
    return str(title)[:160] if title else None


def touched_paths(message: Message) -> list[str]:
    raw = _update(message).get("rawInput") or {}
    if not isinstance(raw, dict):
        return []
    return [raw[key] for key in ("file_path", "path", "notebook_path") if isinstance(raw.get(key), str)]


def usage(message: Message) -> dict | None:
    update = _update(message)
    if update.get("sessionUpdate") != "usage_update":
        return None
    data = {"used": update.get("used"), "size": update.get("size")}
    cost = update.get("cost") or {}
    if isinstance(cost, dict):
        data["cost"] = cost.get("amount")
        data["currency"] = cost.get("currency")
    model = (update.get("_meta") or {}).get("_claude/model")
    if model:
        data["model"] = model
    return data


def _update(message: Message) -> dict:
    return (message.get("params") or {}).get("update") or {}
