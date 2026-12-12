"""Baton as a Hermes toolset: run an agent through acpx, read the run, hand it off."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from .src_bridge import store  # noqa: E402
from . import api  # noqa: E402

TOOLSET = "baton"

_RUN_SCHEMA = {
    "name": "baton_run",
    "description": (
        "Run a prompt on a coding agent (claude, codex, pi, gemini, cursor...) through acpx and "
        "return the run id, the exit code and, when it failed, why: quota, auth, timeout or error. "
        "Use it when the work should happen in another harness."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "agent": {"type": "string", "description": "acpx agent name, for example claude or codex."},
            "prompt": {"type": "string", "description": "The prompt, in full sentences."},
            "cwd": {"type": "string", "description": "Repository to run in. Defaults to the current one."},
            "session": {"type": "string", "description": "Named acpx session. Defaults to baton."},
            "timeout": {"type": "number", "description": "Seconds before the turn is a timeout."},
        },
        "required": ["agent", "prompt"],
    },
}

_STATUS_SCHEMA = {
    "name": "baton_status",
    "description": "What the last baton run did: agent, exit code, kind of failure, tokens, cwd.",
    "parameters": {
        "type": "object",
        "properties": {"run": {"type": "string", "description": "Run id. Defaults to the newest."}},
    },
}

_HANDOFF_SCHEMA = {
    "name": "baton_handoff",
    "description": (
        "Export a dead run's session, write HANDOFF.md from it and continue on another agent. "
        "Use no_launch to write the handoff without starting anything."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "to": {"type": "string", "description": "Agent that continues, for example pi or codex."},
            "run": {"type": "string", "description": "Run id. Defaults to the newest."},
            "next": {"type": "string", "description": "What the next agent should do first."},
            "no_launch": {"type": "boolean", "description": "Write the handoff and stop before starting the agent."},
        },
        "required": ["to"],
    },
}


def register(ctx) -> None:
    def handle_run(args):
        try:
            payload = api.run(
                str(args.get("agent") or ""),
                str(args.get("prompt") or ""),
                cwd=str(args.get("cwd") or "."),
                session=str(args.get("session") or "baton"),
                timeout=args.get("timeout"),
            )
        except SystemExit as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return json.dumps({"ok": payload["rc"] == 0, "run": payload})

    def handle_status(args):
        try:
            run_id, payload = store.load_run(args.get("run"))
        except SystemExit as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return json.dumps({"ok": True, "run": dict(payload, id=run_id)})

    def handle_handoff(args):
        try:
            payload = api.handoff_to(
                str(args.get("to") or ""),
                run_id=args.get("run"),
                next_step=args.get("next"),
                no_launch=bool(args.get("no_launch")),
            )
        except SystemExit as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return json.dumps({"ok": payload["rc"] == 0, "run": payload})

    ctx.register_tool(name="baton_run", toolset=TOOLSET, schema=_RUN_SCHEMA,
                      handler=handle_run, description=_RUN_SCHEMA["description"])
    ctx.register_tool(name="baton_status", toolset=TOOLSET, schema=_STATUS_SCHEMA,
                      handler=handle_status, description=_STATUS_SCHEMA["description"])
    ctx.register_tool(name="baton_handoff", toolset=TOOLSET, schema=_HANDOFF_SCHEMA,
                      handler=handle_handoff, description=_HANDOFF_SCHEMA["description"])


__all__ = ["register"]
