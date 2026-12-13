from __future__ import annotations

import time
from pathlib import Path

from ..agents import Acpx
from ..failures import Failure
from .events import Events
from .run import Run
from .store import RunStore


class CwdMissing(RuntimeError):
    pass


class Runner:
    def __init__(self, acpx: Acpx | None = None, store: RunStore | None = None) -> None:
        self.acpx = acpx or Acpx()
        self.store = store or RunStore()

    def start(
        self,
        agent: str,
        prompt: str,
        cwd: str = ".",
        session: str = "baton",
        timeout: float | None = None,
        model: str | None = None,
        approve: str | None = "--approve-all",
        handoff_from: str | None = None,
    ) -> Run:
        target = Path(cwd)
        if not target.is_dir():
            raise CwdMissing(f"no such directory: {cwd}")
        run = Run(
            id=self.store.new_id(agent),
            agent=agent,
            session=session,
            cwd=str(target.resolve()),
            prompt=prompt,
            model=model,
            handoff_from=handoff_from,
            started=time.time(),
        )
        directory = self.store.dir(run.id)
        prompt_file = directory / "prompt.md"
        prompt_file.write_text(prompt.rstrip() + "\n")
        ensured = self.acpx.ensure(agent, cwd, session)
        if ensured.returncode != 0:
            run.rc = ensured.returncode
            run.ended = time.time()
            failure = Failure.classify(run.rc, ensured.stdout + ensured.stderr)
            run.kind, run.reason = failure.kind, failure.reason
            self.store.save(run)
            return run
        run.rc = self.acpx.stream(
            self._args(agent, session, prompt_file, timeout, model, approve),
            cwd=cwd,
            events=directory / "events.ndjson",
            errors=directory / "stderr.log",
            timeout=timeout,
        )
        run.ended = time.time()
        failure = Failure.classify(run.rc, _output(directory))
        run.kind, run.reason = failure.kind, failure.reason
        events = Events(directory / "events.ndjson")
        run.usage = events.usage()
        run.answer = events.answer()
        run.usage["delta"] = _delta(self.store, run)
        if not run.model:
            run.model = run.usage.get("model")
        self.store.save(run)
        return run

    def _args(self, agent, session, prompt_file, timeout, model, approve) -> list[str]:
        args = ["--format", "json", "--json-strict"]
        if approve:
            args.append(approve)
        if model:
            args += ["--model", model]
        if timeout:
            args += ["--timeout", str(int(timeout))]
        args += [agent, "-s", session, "--file", str(prompt_file)]
        return args


def _output(directory: Path) -> str:
    stderr = directory / "stderr.log"
    events = directory / "events.ndjson"
    parts = [stderr.read_text() if stderr.exists() else ""]
    parts.append(events.read_text()[-8000:] if events.exists() else "")
    return "\n".join(parts)


def _delta(store: RunStore, run: Run) -> int | None:
    used = run.usage.get("used")
    if used is None:
        return None
    previous = store.previous(run)
    if not previous or previous.usage.get("used") is None:
        return used
    earlier = previous.usage["used"]
    return used - earlier if used >= earlier else used
