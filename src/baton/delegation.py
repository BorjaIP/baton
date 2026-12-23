from __future__ import annotations

import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .runs import slug

if TYPE_CHECKING:
    from .service import BatonService

GIT = threading.Lock()


class DelegationEngine:
    def __init__(self, service: "BatonService") -> None:
        self.service = service

    def run(
        self,
        tasks: list[dict[str, Any]],
        max_workers: int = 4,
        isolate: str = "none",
    ) -> dict[str, Any]:
        started = time.monotonic()
        batch = f"{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:4]}"
        workers = max(1, min(max_workers, len(tasks) or 1))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(self._run_one, index, task, batch, isolate) for index, task in enumerate(tasks, 1)
            ]
            try:
                results = [future.result() for future in futures]
            except KeyboardInterrupt:
                executor.shutdown(wait=False, cancel_futures=True)
                self.service.acpx.interrupt()
                raise
        succeeded = sum(1 for item in results if item["ok"])
        return {
            "ok": succeeded == len(results),
            "total": len(results),
            "succeeded": succeeded,
            "failed": len(results) - succeeded,
            "duration_s": round(time.monotonic() - started, 3),
            "results": results,
        }

    def _run_one(self, index: int, task: Any, batch: str, isolate: str) -> dict[str, Any]:
        spec = task if isinstance(task, dict) else {}
        name = str(spec.get("name") or f"task-{index}")
        label = f"{batch}-{index}-{slug(name)}"
        worktree: Path | None = None
        started = time.monotonic()
        try:
            _check(spec)
            cwd = str(spec.get("cwd") or ".")
            if spec.get("worktree", isolate == "worktree"):
                worktree, cwd = _create_worktree(cwd, label)
            run = self.service.run(
                agent=spec.get("agent"),
                prompt=spec["prompt"],
                cwd=cwd,
                session=spec.get("session") or f"delegate-{label}",
                timeout=spec.get("timeout"),
                model=spec.get("model"),
                approve=_approval(spec.get("approve", True)),
                fallback=spec.get("fallback"),
                pool=spec.get("pool"),
            )
            result = dict(run.to_dict(), name=name, ok=not run.failed)
        except (Exception, SystemExit) as fault:
            message = str(fault) or type(fault).__name__
            result = {
                "name": name, "agent": spec.get("agent"), "ok": False, "rc": 1,
                "kind": "error", "reason": message, "error": message,
            }
        result["duration_s"] = round(time.monotonic() - started, 3)
        if worktree is not None:
            result["worktree"] = str(worktree)
        return result


def _check(task: dict[str, Any]) -> None:
    if not str(task.get("prompt") or "").strip():
        raise ValueError("task has no prompt")
    if not (task.get("agent") or task.get("pool") or task.get("fallback")):
        raise ValueError("task has no agent, pool or fallback")


def _approval(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    return "--approve-all" if value else None


def _create_worktree(cwd: str, label: str) -> tuple[Path, str]:
    root = Path(_git(cwd, "rev-parse", "--show-toplevel"))
    inside = _git(cwd, "rev-parse", "--show-prefix")
    target = root.parent / f"{root.name}-worktrees" / f"baton-{label}"
    target.parent.mkdir(parents=True, exist_ok=True)
    with GIT:
        _git(str(root), "worktree", "add", "--detach", str(target))
    nested = target / inside
    if not nested.is_dir():
        raise RuntimeError(f"{inside} is not committed, so the worktree does not have it")
    return target, str(nested)


def _git(cwd: str, *args: str) -> str:
    done = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} failed in {cwd}: {done.stderr.strip()}")
    return done.stdout.strip()
