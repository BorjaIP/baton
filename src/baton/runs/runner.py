from __future__ import annotations

import time
from pathlib import Path

from ..agents import Acpx, AgentRegistry, BatonConfig
from ..failures import CERTAIN_EXITS, Failure, last_message
from .events import Events
from .run import Run
from .store import RunStore


class CwdMissing(RuntimeError):
    pass


class Runner:
    def __init__(
        self,
        acpx: Acpx | None = None,
        store: RunStore | None = None,
        registry: AgentRegistry | None = None,
    ) -> None:
        self.acpx = acpx or Acpx()
        self.store = store or RunStore()
        self.registry = registry or AgentRegistry(config=BatonConfig(home=self.store.home))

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
        self.acpx.require()
        resolved = self.registry.resolve(agent, model=model, approve=(approve not in (None, "--approve-reads")))
        run = Run(
            id=self.store.new_id(agent),
            agent=agent,
            harness=resolved.harness,
            raw_command=resolved.raw_command,
            session=session,
            cwd=str(target.resolve()),
            prompt=prompt,
            model=resolved.model,
            handoff_from=handoff_from,
            started=time.time(),
            kind="running",
        )
        self.store.save(run)
        directory = self.store.dir(run.id)
        prompt_file = directory / "prompt.md"
        prompt_file.write_text(prompt.rstrip() + "\n")
        ensured = self.acpx.ensure(
            resolved.harness,
            cwd,
            session,
            raw_command=resolved.raw_command,
            env=resolved.env or None,
        )
        if ensured.returncode != 0:
            run.rc = ensured.returncode
            run.ended = time.time()
            output = f"{ensured.stdout}\n{ensured.stderr}"
            failure = Failure.classify(run.rc, output)
            run.kind, run.reason = failure.kind, failure.reason or last_message(output)
            self.store.save(run)
            return run
        run.session_opened = True
        self.store.save(run)
        run.rc = self.acpx.stream(
            self.acpx.prompt_args(
                resolved.harness,
                session,
                prompt_file,
                approve=approve,
                raw_command=resolved.raw_command,
                model=resolved.model,
                timeout=timeout,
            ),
            cwd=cwd,
            events=directory / "events.ndjson",
            errors=directory / "stderr.log",
            timeout=timeout,
            env=resolved.env or None,
        )
        run.ended = time.time()
        events = Events(directory / "events.ndjson")
        failure = Failure.classify(run.rc, _output(directory, run.rc, events))
        run.kind, run.reason = failure.kind, failure.reason
        if run.kind == "error":
            run.reason = last_message(_output(directory, run.rc, events))
        run.usage = events.usage()
        run.answer = events.answer()
        run.usage["delta"] = _delta(self.store, run)
        run.model = resolved.model or run.usage.get("model")
        self.store.save(run)
        return run


def _output(directory: Path, rc: int, events: Events) -> str:
    stderr = directory / "stderr.log"
    reported = stderr.read_text(errors="replace") if stderr.exists() else ""
    return reported if rc in CERTAIN_EXITS else f"{reported}\n{events.failure_text()}"


def _delta(store: RunStore, run: Run) -> int | None:
    used = run.usage.get("used")
    if used is None:
        return None
    previous = store.previous(run)
    if not previous or previous.usage.get("used") is None:
        return used
    earlier = previous.usage["used"]
    return used - earlier if used >= earlier else used
