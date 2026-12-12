from __future__ import annotations

import json
import os
import time
from pathlib import Path

def home() -> Path:
    return Path(os.environ.get("BATON_HOME") or Path.home() / ".baton")


def runs_dir() -> Path:
    path = home() / "runs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def new_run_id(agent: str) -> str:
    stamp = time.strftime("%Y%m%dT%H%M%S")
    slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in agent)[:24]
    return f"{stamp}-{slug}"


def run_dir(run_id: str) -> Path:
    path = runs_dir() / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def latest_run() -> str | None:
    entries = sorted((p for p in runs_dir().iterdir() if p.is_dir()), key=lambda p: p.name)
    return entries[-1].name if entries else None


def load_run(run_id: str | None) -> tuple[str, dict]:
    resolved = run_id or latest_run()
    if not resolved:
        raise SystemExit("baton: no runs yet")
    path = runs_dir() / resolved / "run.json"
    if not path.exists():
        raise SystemExit(f"baton: no run {resolved}")
    return resolved, read_json(path)
