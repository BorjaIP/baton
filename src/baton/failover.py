from __future__ import annotations

from typing import TYPE_CHECKING, Any, Sequence

from .runs import Run, slug

if TYPE_CHECKING:
    from .service import BatonService


class Failover:
    def __init__(self, service: "BatonService") -> None:
        self.service = service

    def run(
        self,
        agent: str | None,
        prompt: str,
        fallback: str | Sequence[str] | None = None,
        pool: str | None = None,
        session: str = "baton",
        model: str | None = None,
        **options: Any,
    ) -> Run:
        service = self.service
        ordered = self.order(agent, pool, fallback)
        if not ordered:
            raise ValueError("no agent to run: give one, a pool or a fallback list")
        ready = [target for target in ordered if not service.registry.is_cooled(target)] or ordered
        trail: list[dict[str, Any]] = [
            {"agent": target, "kind": "cooldown"} for target in ordered if target not in ready
        ]
        target, *rest = ready
        current = service.runner.start(
            target, prompt, session=session, model=model if target == agent else None, **options
        )
        while True:
            service.cool_down(target, current)
            if trail:
                current.failover = list(trail)
                service.store.save(current)
            if current.kind != "quota" or not rest:
                return current
            trail.append({"agent": target, "kind": current.kind, "run": current.id})
            target = rest.pop(0)
            current = self._continue(target, current, options)

    def order(
        self,
        agent: str | None,
        pool: str | None,
        fallback: str | Sequence[str] | None,
    ) -> list[str]:
        registry = self.service.registry
        targets = [agent] if agent else []
        targets += registry.pool_targets(pool) if pool else []
        targets += registry.pool_targets(fallback) if fallback else []
        return list(dict.fromkeys(targets))

    def _continue(self, target: str, stopped: Run, options: dict[str, Any]) -> Run:
        if stopped.session_opened:
            handed = self.service.handoff(
                to=target,
                run_id=stopped.id,
                force=True,
                timeout=options.get("timeout"),
                approve=options.get("approve"),
            )
            return self.service.store.load(handed["id"])[1]
        return self.service.runner.start(
            target,
            stopped.prompt,
            session=f"{slug(target)}-retry-{stopped.id}",
            handoff_from=stopped.handoff_from,
            **options,
        )
