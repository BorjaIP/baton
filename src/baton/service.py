from __future__ import annotations

import os
import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Any, Sequence

from .agents import Acpx, AgentRegistry, BatonConfig, CooldownStore, ResolvedAgent
from .agents.catalog import redact
from .failover import Failover
from .handoff import Brief, SessionArchive
from .runs import Run, Runner, RunStore, slug


class HandoffError(RuntimeError):
    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


class BatonService:
    def __init__(
        self,
        home: Path | str | None = None,
        acpx: Acpx | None = None,
        store: RunStore | None = None,
        config: BatonConfig | None = None,
        cooldowns: CooldownStore | None = None,
        registry: AgentRegistry | None = None,
        runner: Runner | None = None,
    ) -> None:
        self.store = store or RunStore(home=Path(home) if home is not None else None)
        self.home = Path(home) if home is not None else self.store.home
        self.acpx = acpx or Acpx()
        self.config = config or BatonConfig(home=self.home)
        self.cooldowns = cooldowns or CooldownStore(home=self.home)
        self.registry = registry or AgentRegistry(config=self.config, cooldowns=self.cooldowns)
        self.runner = runner or Runner(acpx=self.acpx, store=self.store, registry=self.registry)

    def status(self, run_id: str | None = None) -> dict[str, Any]:
        resolved_id, run = self.store.load(run_id)
        return dict(run.to_dict(), id=resolved_id)

    def run(
        self,
        agent: str | None,
        prompt: str,
        cwd: str = ".",
        session: str = "baton",
        timeout: float | None = None,
        model: str | None = None,
        approve: str | None = "--approve-all",
        fallback: str | Sequence[str] | None = None,
        pool: str | None = None,
    ) -> Run:
        options: dict[str, Any] = {
            "cwd": cwd, "session": session, "timeout": timeout, "model": model, "approve": approve,
        }
        if fallback or pool or not agent:
            return self.run_with_failover(agent, prompt, fallback=fallback, pool=pool, **options)
        run = self.runner.start(agent, prompt, **options)
        self.cool_down(agent, run)
        return run

    def run_with_failover(
        self,
        agent: str | None,
        prompt: str,
        fallback: str | Sequence[str] | None = None,
        pool: str | None = None,
        cwd: str = ".",
        session: str = "baton",
        timeout: float | None = None,
        model: str | None = None,
        approve: str | None = "--approve-all",
    ) -> Run:
        return Failover(self).run(
            agent, prompt, fallback=fallback, pool=pool, cwd=cwd, session=session,
            timeout=timeout, model=model, approve=approve,
        )

    def cool_down(self, target: str, run: Run) -> None:
        if run.kind == "quota":
            self.cooldowns.mark(target, seconds=self.config.cooldown_seconds, reason=run.reason)

    def handoff(
        self,
        to: str,
        run_id: str | None = None,
        next_step: str | None = None,
        no_launch: bool = False,
        force: bool = False,
        model: str | None = None,
        timeout: float | None = None,
        approve: str | None = "--approve-all",
    ) -> dict[str, Any]:
        resolved_id, prev = self.store.load(run_id)
        _check_handoff(resolved_id, prev, force)
        archive = self._archive(resolved_id, prev)
        brief_path = self.store.dir(resolved_id) / "HANDOFF.md"
        text = Brief(archive, prev, next_step).text()
        brief_path.write_text(text)
        if no_launch:
            return dict(prev.to_dict(), id=resolved_id, handoff=str(brief_path), launched=False)
        next_run = self.runner.start(
            to,
            text + "\nRead the handoff above and continue the task.",
            cwd=prev.cwd,
            session=f"{slug(to)}-handoff-{resolved_id}",
            timeout=timeout,
            model=model,
            approve=approve,
            handoff_from=resolved_id,
        )
        self.cool_down(to, next_run)
        shutil.copyfile(brief_path, self.store.dir(next_run.id) / "HANDOFF.md")
        return dict(next_run.to_dict(), handoff=str(brief_path), launched=True)

    def _archive(self, run_id: str, prev: Run) -> SessionArchive:
        directory = self.store.dir(run_id)
        archive_path = directory / "session.json"
        events_path = directory / "events.ndjson"
        resolved = self.registry.resolve(prev.agent)
        harness = prev.harness or resolved.harness
        raw_command = prev.raw_command if prev.harness else resolved.raw_command
        env = resolved.env or None
        self.acpx.close(harness, prev.cwd, prev.session, raw_command=raw_command, env=env)
        exported = self.acpx.export(harness, prev.cwd, prev.session, archive_path, raw_command=raw_command, env=env)
        if exported.returncode == 0 and archive_path.exists():
            try:
                archive = SessionArchive.from_file(archive_path)
            except (ValueError, AttributeError):
                archive = SessionArchive([])
            if archive.history:
                return archive
        elif not events_path.exists() and not prev.session_opened:
            raise HandoffError(f"export failed (exit {exported.returncode}) {exported.stderr.strip()[:300]}", code=1)
        return SessionArchive.from_events(events_path, fallback_prompt=prev.prompt)

    def agents(self) -> dict[str, Any]:
        return {
            "harnesses": [self._agent_entry(agent) for agent in self.registry.list_harnesses()],
            "aliases": [self._agent_entry(agent) for agent in self.registry.list_aliases()],
            "pools": self.config.pools,
            "cooldowns": self.cooldowns.active(),
        }

    def configure(self, action: str, **fields: Any) -> dict[str, Any]:
        if action == "clear_cooldown":
            self.cooldowns.clear(fields.get("target"))
            return {"action": action, "target": fields.get("target"), "cleared": True}
        actions = {
            "set_alias": self._set_alias,
            "set_pool": self._set_pool,
            "set_harness": self._set_harness,
            "remove_alias": lambda name, **_: {"removed": self.config.remove_alias(name)},
            "remove_pool": lambda name, **_: {"removed": self.config.remove_pool(name)},
        }
        if action not in actions:
            raise ValueError(f"unknown configure action: {action}")
        if not fields.get("name"):
            raise ValueError(f"{action} needs a name")
        return {"action": action, "name": fields["name"], **actions[action](**fields)}

    def _set_alias(self, name: str, harness: str | None = None, env: dict | None = None, **fields: Any) -> dict:
        if not harness:
            raise ValueError("set_alias needs a harness")
        if self.registry.is_alias(harness) and harness != name:
            raise ValueError(f"{harness} is an alias; point {name} at a harness")
        entry = self.config.set_alias(
            name, harness, model=fields.get("model"), env=_expand(env), command=fields.get("command")
        )
        return {"alias": _public(entry)}

    def _set_pool(self, name: str, targets: str | Sequence[str] | None = None, **_: Any) -> dict:
        items = self.registry.pool_targets(targets.split(",") if isinstance(targets, str) else targets or [])
        if not items:
            raise ValueError("set_pool needs at least one target")
        return {"targets": self.config.set_pool(name, items)}

    def _set_harness(self, name: str, env: dict | None = None, **fields: Any) -> dict:
        entry = self.config.set_harness(
            name, binary=fields.get("binary"), command=fields.get("command"), env=_expand(env),
            model=fields.get("model"),
        )
        return {"harness": _public(entry)}

    def delegate(self, tasks: list[dict[str, Any]], max_workers: int = 4, isolate: str = "none") -> dict[str, Any]:
        from .delegation import DelegationEngine

        return DelegationEngine(self).run(tasks, max_workers=max_workers, isolate=isolate)

    def _agent_entry(self, resolved: ResolvedAgent) -> dict[str, Any]:
        return {**_public(asdict(resolved)), "cooled_down": self.registry.is_cooled(resolved.name)}


def _check_handoff(run_id: str, run: Run, force: bool) -> None:
    if not run.failed and not force:
        state = "is still recorded as running" if run.kind == "running" else "succeeded"
        raise HandoffError(f"run {run_id} {state}; pass --force to hand it off anyway", code=2)
    if run.kind == "no-session" or (run.kind == "auth" and not run.session_opened):
        raise HandoffError(f"run {run_id} stopped with {run.kind}; the agent never opened a session", code=4)


def _public(entry: dict[str, Any]) -> dict[str, Any]:
    return {**entry, "env": redact(entry["env"])} if entry.get("env") else entry


def _expand(env: dict | None) -> dict[str, str] | None:
    return {str(key): os.path.expanduser(str(value)) for key, value in env.items()} if env else None
