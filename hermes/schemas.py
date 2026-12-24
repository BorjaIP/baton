from __future__ import annotations

from typing import Any

AGENT = "Harness, alias or agent@model, for example claude, codex, claude-work or codex@gpt-5. baton_agents lists them."
FALLBACK = "Agents to continue on, in order, when the quota runs out."
POOL = "Pool name, comma-separated agents, or auto for every installed harness."


def _text(description: str, **extra: Any) -> dict:
    return {"type": "string", "description": description, **extra}


def _list(description: str) -> dict:
    return {"type": "array", "items": {"type": "string"}, "description": description}


def _schema(name: str, description: str, properties: dict, required: tuple[str, ...] = ()) -> dict:
    parameters: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        parameters["required"] = list(required)
    return {"name": name, "description": description, "parameters": parameters}


WORK = {
    "agent": _text(AGENT),
    "prompt": _text("The prompt, in full sentences."),
    "cwd": _text("Absolute path of the repository to run in."),
    "model": _text("Model id for the agent."),
    "session": _text("Named acpx session."),
    "timeout": {"type": "number", "description": "Seconds before the turn is a timeout."},
    "fallback": _list(FALLBACK),
    "pool": _text(POOL),
}

SCHEMAS = [
    _schema(
        "baton_agents",
        "List the coding agents baton can start on this machine: harnesses with their binary, account and model "
        "aliases, failover pools, and which ones are cooling down after a quota error.",
        {},
    ),
    _schema(
        "baton_configure",
        "Change baton's own config: account or model aliases, failover pools, harness overrides, cooldowns.",
        {
            "action": _text("What to change.", enum=[
                "set_alias", "remove_alias", "set_pool", "remove_pool", "set_harness", "clear_cooldown",
            ]),
            "name": _text("Alias, pool or harness name. Needed by every action except clear_cooldown."),
            "harness": _text("set_alias: harness behind the alias, for example claude."),
            "model": _text("set_alias, set_harness: default model."),
            "command": _text("set_alias, set_harness: raw ACP command that replaces the stock one."),
            "binary": _text("set_harness: path of the binary."),
            "env": {
                "type": "object",
                "additionalProperties": {"type": "string"},
                "description": "set_alias, set_harness: environment, for example CLAUDE_CONFIG_DIR for a second account.",
            },
            "targets": _list("set_pool: agents in failover order."),
            "target": _text("clear_cooldown: agent to clear. Leave out to clear all."),
        },
        ("action",),
    ),
    _schema(
        "baton_run",
        "Run a prompt on a coding agent through acpx and return the run: id, answer, exit code and, when it failed, "
        "why (quota, auth, timeout, error). With fallback or pool, a quota error hands the session to the next agent.",
        WORK,
        ("prompt",),
    ),
    _schema(
        "baton_status",
        "What a baton run did: agent, exit code, kind of failure, usage, model, cwd.",
        {"run": _text("Run id. Defaults to the newest.")},
    ),
    _schema(
        "baton_handoff",
        "Move a run to another agent: export its session, write HANDOFF.md and continue there. Works on failed and on "
        "finished runs. Use no_launch to write the handoff without starting anything.",
        {
            "to": _text(AGENT),
            "run": _text("Run id. Defaults to the newest."),
            "next": _text("What the next agent should do first."),
            "model": _text("Model id for the next agent."),
            "timeout": WORK["timeout"],
            "no_launch": {"type": "boolean", "description": "Write the handoff and stop."},
            "force": {"type": "boolean", "description": "Default true. False refuses a run that did not fail."},
        },
        ("to",),
    ),
    _schema(
        "baton_delegate",
        "Run several tasks at the same time, each on its own agent, and return every result in order. One failing "
        "task does not stop the others. Use isolate=worktree when the tasks write to the same repository.",
        {
            "tasks": {
                "type": "array",
                "description": "Tasks to run in parallel.",
                "items": {
                    "type": "object",
                    "properties": {
                        **WORK,
                        "name": _text("Label for the result."),
                        "worktree": {"type": "boolean", "description": "Overrides isolate for this task."},
                        "approve": {"type": "boolean", "description": "Default true. False only allows reads."},
                    },
                    "required": ["prompt"],
                },
            },
            "isolate": _text("worktree gives each task a detached git worktree of HEAD.", enum=["none", "worktree"]),
            "max_workers": {"type": "integer", "description": "Tasks running at once. Defaults to 4."},
        },
        ("tasks",),
    ),
]
