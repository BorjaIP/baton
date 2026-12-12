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
        "tokens": None,
    }
    text = stderr.read_text() if stderr.exists() else ""
    payload["kind"], payload["reason"] = errors.classify(rc, text)
    payload["tokens"] = tokens_from(events)
    store.write_json(directory / "run.json", payload)
    return payload


def tokens_from(events: Path) -> dict | None:
    if not events.exists():
        return None
    total = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    seen = False
    for line in events.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        usage = (message.get("params") or {}).get("usage") or message.get("usage")
        if isinstance(usage, dict):
            seen = True
            for key in total:
                value = usage.get(key) or usage.get(f"{key}_tokens") or 0
                if isinstance(value, (int, float)):
                    total[key] += int(value)
    return total if seen else None
