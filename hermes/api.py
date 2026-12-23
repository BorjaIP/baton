from __future__ import annotations

import os
from typing import Any

from .src_bridge import BatonService


def run(args: dict[str, Any]) -> dict:
    return BatonService().run(
        args.get("agent"),
        _text(args, "prompt"),
        cwd=_folder(args.get("cwd")),
        session=args.get("session") or "baton",
        timeout=args.get("timeout"),
        model=args.get("model"),
        fallback=args.get("fallback"),
        pool=args.get("pool"),
    ).to_dict()


def status(args: dict[str, Any]) -> dict:
    return BatonService().status(args.get("run"))


def handoff(args: dict[str, Any]) -> dict:
    return BatonService().handoff(
        _text(args, "to"),
        run_id=args.get("run"),
        next_step=args.get("next"),
        no_launch=bool(args.get("no_launch")),
        force=bool(args.get("force", True)),
        model=args.get("model"),
        timeout=args.get("timeout"),
    )


def delegate(args: dict[str, Any]) -> dict:
    tasks = args.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("tasks must be a list with at least one task")
    placed = [{**task, "cwd": _folder(task.get("cwd"))} if isinstance(task, dict) else task for task in tasks]
    return BatonService().delegate(
        placed, max_workers=int(args.get("max_workers") or 4), isolate=args.get("isolate") or "none"
    )


def agents(_args: dict[str, Any]) -> dict:
    return BatonService().agents()


def configure(args: dict[str, Any]) -> dict:
    fields = {key: value for key, value in args.items() if key != "action" and value is not None}
    return BatonService().configure(_text(args, "action"), **fields)


def _text(args: dict[str, Any], key: str) -> str:
    value = str(args.get(key) or "")
    if not value.strip():
        raise ValueError(f"{key} is required")
    return value


def _folder(value: Any) -> str:
    return os.path.expanduser(str(value or "."))
