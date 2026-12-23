from __future__ import annotations

import os
import time
from pathlib import Path

from .run import Run


def slug(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in value)


class RunStore:
    def __init__(self, home: Path | None = None) -> None:
        self._home = home

    @property
    def home(self) -> Path:
        return self._home or Path(os.environ.get("BATON_HOME") or Path.home() / ".baton")

    @property
    def runs_dir(self) -> Path:
        path = self.home / "runs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def new_id(self, agent: str) -> str:
        stamp = time.strftime("%Y%m%dT%H%M%S")
        base = f"{stamp}-{slug(agent)[:24]}"
        candidate, n = base, 1
        while True:
            try:
                (self.runs_dir / candidate).mkdir()
                return candidate
            except FileExistsError:
                n += 1
                candidate = f"{base}-{n}"

    def dir(self, run_id: str) -> Path:
        path = self.runs_dir / run_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save(self, run: Run) -> None:
        run.save(self.dir(run.id) / "run.json")

    def latest_id(self) -> str | None:
        entries = sorted((p for p in self.runs_dir.iterdir() if p.is_dir()), key=lambda p: p.name)
        return entries[-1].name if entries else None

    def previous(self, run: Run) -> Run | None:
        for path in sorted(self.runs_dir.glob("*/run.json"), reverse=True):
            if path.parent.name == run.id:
                continue
            other = Run.load(path)
            if (other.agent, other.session, other.cwd) != (run.agent, run.session, run.cwd):
                continue
            if (other.usage or {}).get("used") is None:
                continue
            return other
        return None

    def load(self, run_id: str | None = None) -> tuple[str, Run]:
        resolved = run_id or self.latest_id()
        if not resolved:
            raise SystemExit("baton: no runs yet")
        path = self.runs_dir / resolved / "run.json"
        if not path.exists():
            raise SystemExit(f"baton: no run {resolved}")
        return resolved, Run.load(path)
