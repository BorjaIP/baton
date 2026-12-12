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
        self.acpx.ensure(agent, cwd, session)
        run.rc = self.acpx.stream(
            self._args(agent, session, prompt_file, timeout, model, approve),
            cwd=cwd,
            events=directory / "events.ndjson",
            errors=directory / "stderr.log",
            timeout=timeout,
        )
        run.ended = time.time()
        stderr = directory / "stderr.log"
        failure = Failure.classify(run.rc, stderr.read_text() if stderr.exists() else "")
        run.kind, run.reason = failure.kind, failure.reason
        events = Events(directory / "events.ndjson")
        run.usage = events.usage()
        run.answer = events.answer()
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
