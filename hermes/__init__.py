from __future__ import annotations

import json
from typing import Any, Callable

from . import api
from .schemas import SCHEMAS
from .src_bridge import HandoffError

TOOLSET = "baton"

HANDLERS: dict[str, tuple[str, Callable[[dict], dict]]] = {
    "baton_agents": ("agents", api.agents),
    "baton_configure": ("config", api.configure),
    "baton_run": ("run", api.run),
    "baton_status": ("run", api.status),
    "baton_handoff": ("run", api.handoff),
    "baton_delegate": ("delegation", api.delegate),
}


def register(ctx) -> None:
    for schema in SCHEMAS:
        key, work = HANDLERS[schema["name"]]
        ctx.register_tool(
            name=schema["name"],
            toolset=TOOLSET,
            schema=schema,
            handler=_handler(key, work),
            description=schema["description"],
        )


def _handler(key: str, work: Callable[[dict], dict]) -> Callable[[dict], str]:
    def handle(args: dict[str, Any]) -> str:
        try:
            return json.dumps({"ok": True, key: work(args or {})})
        except (HandoffError, SystemExit) as stopped:
            return json.dumps({"ok": False, "error": str(stopped)})
        except Exception as fault:
            return json.dumps({"ok": False, "error": f"{type(fault).__name__}: {fault}"})

    return handle


__all__ = ["register"]
