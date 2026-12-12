from __future__ import annotations

import json
import time
from pathlib import Path

from . import acpx, errors, store


def run(
    agent: str,
    prompt: str,
    cwd: str = ".",
    session: str = "baton",
    timeout: float | None = None,
    model: str | None = None,
    approve: str = "--approve-all",
) -> dict:
    run_id = store.new_run_id(agent)
    directory = store.run_dir(run_id)
    prompt_file = directory / "prompt.md"
    prompt_file.write_text(prompt.rstrip() + "\n")
    events = directory / "events.ndjson"
    stderr = directory / "stderr.log"

    args = ["--cwd", cwd, "--format", "json", "--json-strict"]
    if approve:
        args.append(approve)
    if model:
        args += ["--model", model]
    if timeout:
        args += ["--timeout", str(int(timeout))]
    args += [agent, "-s", session, "--file", str(prompt_file)]

    started = time.time()
    acpx.ensure_session(agent, cwd, session)
    try:
        rc = acpx.stream(args, cwd=cwd, events=events, errors=stderr, timeout=timeout)
    except FileNotFoundError:
        raise SystemExit(f"baton: {acpx.binary()} is not on PATH")
    payload = {
        "id": run_id,
        "agent": agent,
        "session": session,
        "cwd": str(Path(cwd).resolve()),
        "prompt": prompt,
        "model": model,
        "rc": rc,
        "started": started,
        "ended": time.time(),
        "kind": None,
        "reason": None,
        "usage": None,
        "answer": None,
    }
    text = stderr.read_text() if stderr.exists() else ""
    payload["kind"], payload["reason"] = errors.classify(rc, text)
    payload["usage"] = usage_from(events)
    payload["answer"] = answer_from(events)
    if payload["usage"] and not payload["model"]:
        payload["model"] = payload["usage"].get("model")
    store.write_json(directory / "run.json", payload)
    return payload


def usage_from(events: Path) -> dict | None:
    if not events.exists():
        return None
    usage: dict = {}
    for line in events.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        params = message.get("params") or {}
        update = params.get("update") or {}
        if update.get("sessionUpdate") == "usage_update":
            usage["used"] = update.get("used")
            usage["size"] = update.get("size")
            cost = update.get("cost") or {}
            if isinstance(cost, dict):
                usage["cost"] = cost.get("amount")
                usage["currency"] = cost.get("currency")
        meta = params.get("_meta") or update.get("_meta") or {}
        model = meta.get("_claude/model")
        if model:
            usage["model"] = model
        raw = params.get("usage") or message.get("usage")
        if isinstance(raw, dict):
            for key, value in raw.items():
                if isinstance(value, (int, float)):
                    usage[key] = usage.get(key, 0) + int(value)
    return usage or None


def answer_from(events: Path) -> str | None:
    if not events.exists():
        return None
    chunks: list[str] = []
    for line in events.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        update = (message.get("params") or {}).get("update") or {}
        if update.get("sessionUpdate") != "agent_message_chunk":
            continue
        content = update.get("content") or {}
        text = content.get("text") if isinstance(content, dict) else None
        if text:
            chunks.append(text)
    answer = "".join(chunks).strip()
    return answer or None
