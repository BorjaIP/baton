from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import VERSION, acpx, handoff, runner, store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="baton", description="Run a coding agent, hand it off when it dies.")
    parser.add_argument("--version", action="version", version=f"baton {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="start a prompt on an agent through acpx")
    run_cmd.add_argument("agent")
    run_cmd.add_argument("--task", help="file with the prompt; defaults to stdin")
    run_cmd.add_argument("--text", help="prompt inline")
    run_cmd.add_argument("--cwd", default=".")
    run_cmd.add_argument("--session", default="baton")
    run_cmd.add_argument("--timeout", type=float)
    run_cmd.add_argument("--model")
    run_cmd.add_argument("--no-approve", action="store_true")
    run_cmd.add_argument("--json", action="store_true")

    status_cmd = sub.add_parser("status", help="what the last run did")
    status_cmd.add_argument("--run")
    status_cmd.add_argument("--json", action="store_true")

    handoff_cmd = sub.add_parser("handoff", help="export the dead session and continue on another agent")
    handoff_cmd.add_argument("--run")
    handoff_cmd.add_argument("--to", required=True)
    handoff_cmd.add_argument("--next", help="what the next agent should do first")
    handoff_cmd.add_argument("--no-launch", action="store_true", help="stop after writing the handoff")
    handoff_cmd.add_argument("--force", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args)
    if args.command == "status":
        return _status(args)
    return _handoff(args)


def _run(args) -> int:
    prompt = args.text or ""
    if args.task:
        prompt = Path(args.task).read_text()
    if not prompt:
        prompt = sys.stdin.read()
    if not prompt.strip():
        print("baton: empty prompt", file=sys.stderr)
        return 2
    payload = runner.run(
        args.agent,
        prompt,
        cwd=args.cwd,
        session=args.session,
        timeout=args.timeout,
        model=args.model,
        approve=None if args.no_approve else "--approve-all",
    )
    if args.json:
        print(json.dumps(payload))
    else:
        if payload.get("answer"):
            print(payload["answer"])
        print(f"baton: {payload['id']} · {payload['agent']} · {payload['kind']} (exit {payload['rc']})")
        if payload["reason"]:
            print(f"baton: {payload['reason']}")
    return int(payload["rc"])


def _status(args) -> int:
    run_id, payload = store.load_run(args.run)
    payload = dict(payload, id=run_id)
    if args.json:
        print(json.dumps(payload))
        return 0
    print(f"run      {run_id}")
    print(f"agent    {payload['agent']} · session {payload['session']}")
    print(f"cwd      {payload['cwd']}")
    print(f"result   {payload['kind']} (exit {payload['rc']})")
    if payload.get("reason"):
        print(f"reason   {payload['reason']}")
    usage = payload.get("usage") or {}
    if usage:
        line = f"usage    {usage.get('used', 0)} of {usage.get('size', 0)}"
        if usage.get("cost"):
            line += f" · {usage['cost']:.4f} {usage.get('currency', 'USD')}"
        print(line)
    if payload.get("model"):
        print(f"model    {payload['model']}")
    return 0


def _handoff(args) -> int:
    run_id, payload = store.load_run(args.run)
    if payload.get("rc") == 0 and not args.force:
        print("baton: that run succeeded; pass --force to hand it off anyway", file=sys.stderr)
        return 2
    directory = store.run_dir(run_id)
    acpx.close_session(payload["agent"], payload["cwd"], payload["session"])
    archive_path = directory / "session.json"
    exported = acpx.export_session(payload["agent"], payload["cwd"], payload["session"], archive_path)
    if exported.returncode != 0:
        print(f"baton: export failed (exit {exported.returncode}) {exported.stderr.strip()[:300]}", file=sys.stderr)
        return 1
    brief = handoff.build(handoff.load(archive_path), payload, args.next)
    brief_path = directory / "HANDOFF.md"
    brief_path.write_text(brief)
    print(brief_path)
    if args.no_launch:
        print(f"baton: handoff written, {args.to} not started")
        return 0
    payload = runner.run(
        args.to,
        brief + "\nRead the handoff above and continue the task.",
        cwd=payload["cwd"],
        session=f"{args.to}-handoff",
        approve="--approve-all",
    )
    shutil.copyfile(brief_path, store.run_dir(payload["id"]) / "HANDOFF.md")
    print(f"baton: {payload['id']} · {payload['agent']} · {payload['kind']} (exit {payload['rc']})")
    return int(payload["rc"])


if __name__ == "__main__":
    raise SystemExit(main())
