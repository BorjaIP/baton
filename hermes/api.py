from __future__ import annotations

from pathlib import Path

from .src_bridge import acpx, runner, store
from baton.handoff import build, load


def run(agent: str, prompt: str, cwd: str = ".", session: str = "baton", timeout=None) -> dict:
    return runner.run(agent, prompt, cwd=cwd, session=session, timeout=timeout)


def handoff_to(to: str, run_id: str | None = None, next_step: str | None = None, no_launch: bool = False) -> dict:
    resolved, payload = store.load_run(run_id)
    directory = store.run_dir(resolved)
    acpx.close_session(payload["agent"], payload["cwd"], payload["session"])
    archive_path = directory / "session.json"
    acpx.export_session(payload["agent"], payload["cwd"], payload["session"], archive_path)
    brief = build(load(archive_path), payload, next_step)
    (directory / "HANDOFF.md").write_text(brief)
    if no_launch:
        return dict(payload, handoff=str(directory / "HANDOFF.md"), launched=False)
    return runner.run(to, brief + "\nRead the handoff above and continue the task.",
                      cwd=payload["cwd"], session=f"{to}-handoff")


def status(run_id: str | None = None) -> dict:
    resolved, payload = store.load_run(run_id)
    return dict(payload, id=resolved)
