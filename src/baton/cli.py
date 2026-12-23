from __future__ import annotations

import json
import signal
import sys
import time
from pathlib import Path
from typing import Any

from . import cli_args
from .agents import AcpxMissing
from .runs import CwdMissing, RunStore
from .service import BatonService, HandoffError


def main(argv: list[str] | None = None) -> int:
    args = cli_args.build().parse_args(argv)
    handlers = {
        "run": _run,
        "status": _status,
        "handoff": _handoff,
        "delegate": _delegate,
        "agents": _agents,
        "alias": _alias,
        "pool": _pool,
    }
    previous = signal.signal(signal.SIGTERM, _interrupt)
    try:
        return handlers[args.command](args)
    except KeyboardInterrupt:
        print("baton: interrupted", file=sys.stderr)
        return 130
    except (AcpxMissing, CwdMissing, OSError, ValueError) as fault:
        print(f"baton: {fault}", file=sys.stderr)
        return 1
    finally:
        signal.signal(signal.SIGTERM, previous)


def _interrupt(*_: Any) -> None:
    raise KeyboardInterrupt


def _service() -> BatonService:
    return BatonService(store=RunStore())


def _read_prompt(args: Any) -> str:
    return args.text or (Path(args.task).read_text() if args.task else sys.stdin.read())


def _run(args: Any) -> int:
    prompt = _read_prompt(args)
    if not prompt.strip():
        print("baton: empty prompt", file=sys.stderr)
        return 2
    run = _service().run(
        args.agent,
        prompt,
        cwd=args.cwd,
        session=args.session,
        timeout=args.timeout,
        model=args.model,
        approve=None if args.no_approve else "--approve-all",
        fallback=args.fallback,
        pool=args.pool,
    )
    if args.json:
        print(json.dumps(run.to_dict()))
    else:
        if run.answer:
            print(run.answer)
        for step in run.failover:
            print(f"baton: skipped {step['agent']} · {step['kind']}")
        print(f"baton: {run.id} · {run.agent} · {run.kind} (exit {run.rc})")
        if run.reason:
            print(f"baton: {run.reason}")
    return run.rc


def _status(args: Any) -> int:
    data = _service().status(args.run)
    if args.json:
        print(json.dumps(data))
        return 0
    print(f"run      {data['id']}")
    print(f"agent    {data['agent']} · session {data['session']}")
    print(f"cwd      {data['cwd']}")
    print(f"result   {data['kind']} (exit {data['rc']})")
    if data.get("reason"):
        print(f"reason   {data['reason']}")
    usage = data.get("usage") or {}
    if usage.get("used"):
        line = f"usage    {usage['used']} of {usage.get('size', 0)}"
        if usage.get("cost"):
            line += f" · {usage['cost']:.4f} {usage.get('currency', 'USD')}"
        print(line)
    if data.get("model"):
        print(f"model    {data['model']}")
    return 0


def _handoff(args: Any) -> int:
    try:
        result = _service().handoff(
            args.to,
            run_id=args.run,
            next_step=args.next,
            no_launch=args.no_launch,
            force=args.force,
            model=args.model,
            timeout=args.timeout,
            approve=None if args.no_approve else "--approve-all",
        )
    except HandoffError as err:
        print(f"baton: {err}", file=sys.stderr)
        return err.code
    if args.json:
        print(json.dumps(result))
        return 0 if not result.get("launched") else int(result["rc"])
    print(result["handoff"])
    if not result.get("launched"):
        print(f"baton: handoff written, {args.to} not started")
        return 0
    print(f"baton: {result['id']} · {result['agent']} · {result['kind']} (exit {result['rc']})")
    return int(result["rc"])


def _delegate(args: Any) -> int:
    tasks = _build_delegate_tasks(args)
    if not tasks:
        print("baton: no delegation tasks provided", file=sys.stderr)
        return 2
    result = _service().delegate(tasks, max_workers=args.max_workers, isolate=args.isolate)
    if args.json:
        print(json.dumps(result))
    else:
        for item in result["results"]:
            status = "ok" if item.get("ok") else f"failed ({item.get('kind', 'error')})"
            print(f"## {item['name']} · {item.get('agent')} · {status}")
            for line in (item.get("answer"), item.get("reason"), item.get("worktree")):
                if line:
                    print(line)
        print(f"baton: {result['succeeded']}/{result['total']} succeeded in {result['duration_s']}s")
    return 0 if result["ok"] else 1


def _build_delegate_tasks(args: Any) -> list[dict[str, Any]]:
    shared = {"cwd": args.cwd, "timeout": args.timeout, "fallback": args.fallback, "pool": args.pool}
    if args.spec:
        raw = json.loads(Path(args.spec).read_text())
        listed = raw.get("tasks") if isinstance(raw, dict) else raw
        if not isinstance(listed, list) or not all(isinstance(task, dict) for task in listed):
            raise ValueError(f"{args.spec} must hold a list of task objects, or an object with a tasks list")
        return [{**shared, **task} for task in listed]
    if args.item:
        pairs = [item.partition("::") for item in args.item]
        broken = [agent for agent, separator, prompt in pairs if not (agent and separator and prompt.strip())]
        if broken:
            raise ValueError(f"invalid --item {broken[0]!r}, expected AGENT::PROMPT")
        return [{"agent": agent, "prompt": prompt, **shared} for agent, _, prompt in pairs]
    names = [name.strip() for name in (args.agents or "").split(",") if name.strip()]
    prompt = _read_prompt(args) if names else ""
    return [{"agent": name, "prompt": prompt, "name": name, **shared} for name in names] if prompt.strip() else []


def _agents(args: Any) -> int:
    data = _service().agents()
    if args.json:
        print(json.dumps(data))
        return 0
    for agent in data["harnesses"]:
        print(f"harness  {agent['name']} · {agent['binary'] or 'missing'}{_cooled(agent)}")
    for agent in data["aliases"]:
        if agent["installed"]:
            print(f"alias    {_describe(agent)}{_cooled(agent)}")
    for name, targets in data["pools"].items():
        print(f"pool     {name}: {', '.join(targets)}")
    for name, entry in data["cooldowns"].items():
        print(f"cooldown {name}: {max(0, int(entry['until'] - time.time()))}s left")
    return 0


def _describe(agent: dict[str, Any]) -> str:
    detail = [agent[key] for key in ("model", "account") if agent.get(key)]
    return f"{agent['name']} -> {agent['harness']}" + (f" ({', '.join(detail)})" if detail else "")


def _cooled(agent: dict[str, Any]) -> str:
    return " · cooling down" if agent["cooled_down"] else ""


def _alias(args: Any) -> int:
    svc = _service()
    if args.alias_command == "list":
        aliases = svc.agents()["aliases"]
        if args.json:
            print(json.dumps(aliases))
        else:
            for agent in aliases:
                print(_describe(agent))
        return 0
    if args.alias_command == "set":
        pairs = [item.partition("=") for item in args.env]
        if not all(key and separator for key, separator, _ in pairs):
            raise ValueError("--env needs KEY=VALUE")
        env = {key: value for key, _, value in pairs} or None
        print(json.dumps(svc.configure(
            "set_alias", name=args.name, harness=args.harness, model=args.model, command=args.raw_command, env=env
        )))
        return 0
    res = svc.configure("remove_alias", name=args.name)
    print(json.dumps(res))
    return 0 if res["removed"] else 1


def _pool(args: Any) -> int:
    svc = _service()
    if args.pool_command == "list":
        pools = svc.agents()["pools"]
        if args.json:
            print(json.dumps(pools))
        else:
            for name, targets in pools.items():
                print(f"{name}: {', '.join(targets)}")
        return 0
    if args.pool_command == "set":
        print(json.dumps(svc.configure("set_pool", name=args.name, targets=args.targets)))
        return 0
    if args.pool_command == "rm":
        res = svc.configure("remove_pool", name=args.name)
        print(json.dumps(res))
        return 0 if res["removed"] else 1
    print(json.dumps(svc.configure("clear_cooldown", target=args.target)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
