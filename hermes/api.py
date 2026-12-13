from __future__ import annotations

from .src_bridge import Acpx, Brief, Runner, RunStore, SessionArchive


def run(agent: str, prompt: str, cwd: str = ".", session: str = "baton", timeout=None):
    return Runner().start(agent, prompt, cwd=cwd, session=session, timeout=timeout)


def handoff_to(to: str, run_id: str | None = None, next_step: str | None = None, no_launch: bool = False):
    store = RunStore()
    resolved, run = store.load(run_id)
    directory = store.dir(resolved)
    acpx = Acpx()
    acpx.close(run.agent, run.cwd, run.session)
    archive_path = directory / "session.json"
    acpx.export(run.agent, run.cwd, run.session, archive_path)
    brief = Brief(SessionArchive.from_file(archive_path), run, next_step)
    brief_path = directory / "HANDOFF.md"
    brief_path.write_text(brief.text())
    if no_launch:
        return dict(run.to_dict(), handoff=str(brief_path), launched=False)
    next_run = Runner().start(
        to,
        brief_path.read_text() + "\nRead the handoff above and continue the task.",
        cwd=run.cwd,
        session=f"{to}-handoff-{resolved}",
        handoff_from=resolved,
    )
    return next_run.to_dict()


def status(run_id: str | None = None) -> dict:
    resolved, run = RunStore().load(run_id)
    return dict(run.to_dict(), id=resolved)
