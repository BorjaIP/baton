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
    return " ".join(str(title).split())[:160] if title else None


def touched_paths(message: Message) -> list[str]:
    update = _update(message)
    raw = update.get("rawInput")
    found = [raw.get(key) for key in ("file_path", "path", "notebook_path")] if isinstance(raw, dict) else []
    for key in ("locations", "content"):
        entries = update.get(key)
        if isinstance(entries, list):
            found += [entry.get("path") for entry in entries if isinstance(entry, dict)]
    return list(dict.fromkeys(path for path in found if isinstance(path, str) and path))


MODEL_META_KEYS = (
    "_claude/model",
    "model",
    "modelId",
    "_codex/model",
    "_gemini/model",
    "_antigravity/model",
)


def model_name(message: Message) -> str | None:
    update = _update(message)
    for key in ("model", "modelId"):
        value = update.get(key)
        if isinstance(value, str) and value:
            return value
    meta = update.get("_meta")
    if isinstance(meta, dict):
        for key in MODEL_META_KEYS:
            value = meta.get(key)
            if isinstance(value, str) and value:
                return value
    if update.get("sessionUpdate") == "config_option_update":
        options = update.get("configOptions")
        if isinstance(options, list):
            for item in options:
                if isinstance(item, dict) and item.get("id") in ("model",) or (
                    isinstance(item, dict) and item.get("name") == "model"
                ):
                    value = item.get("currentValue")
                    if isinstance(value, str) and value:
                        return value
        option = update.get("option") if isinstance(update.get("option"), dict) else update
        if option.get("id") == "model" or option.get("name") == "model":
            value = option.get("currentValue") or update.get("currentValue")
            if isinstance(value, str) and value:
                return value
    result = message.get("result")
    if isinstance(result, dict):
        if isinstance(result.get("model"), str) and result.get("model"):
            return result["model"]
        models = result.get("models")
        if isinstance(models, dict):
            current = models.get("currentModelId")
            if isinstance(current, str) and current:
                return current
    return None


def usage(message: Message) -> dict | None:
    update = _update(message)
    if update.get("sessionUpdate") != "usage_update":
        return None
    data = {"used": update.get("used"), "size": update.get("size")}
    cost = update.get("cost") or {}
    if isinstance(cost, dict):
        data["cost"] = cost.get("amount")
        data["currency"] = cost.get("currency")
    model = model_name(message)
    if model:
        data["model"] = model
    return data


def _update(message: Message) -> dict:
    return (message.get("params") or {}).get("update") or {}
