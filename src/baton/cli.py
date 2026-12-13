from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import VERSION
from .agents import Acpx, AcpxMissing
from .handoff import Brief, SessionArchive
from .runs import CwdMissing, Runner, RunStore


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return {"run": _run, "status": _status, "handoff": _handoff}[args.command](args)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="baton", description="Run a coding agent, hand it off when it dies.")
    parser.add_argument("--version", action="version", version=f"baton {VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="start a prompt on an agent through acpx")
    run.add_argument("agent")
    run.add_argument("--task", help="file with the prompt, defaults to stdin")
    run.add_argument("--text", help="prompt inline")
    run.add_argument("--cwd", default=".")
    run.add_argument("--session", default="baton")
    run.add_argument("--timeout", type=float)
    run.add_argument("--model")
    run.add_argument("--no-approve", action="store_true")
    run.add_argument("--json", action="store_true")

    status = commands.add_parser("status", help="what the last run did")
    status.add_argument("--run")
    status.add_argument("--json", action="store_true")

    handoff = commands.add_parser("handoff", help="export the dead session and continue on another agent")
    handoff.add_argument("--run")
    handoff.add_argument("--to", required=True)
    handoff.add_argument("--next", help="what the next agent should do first")
    handoff.add_argument("--no-launch", action="store_true", help="stop after writing the handoff")
    handoff.add_argument("--force", action="store_true")
    return parser


def _run(args) -> int:
    prompt = args.text or (Path(args.task).read_text() if args.task else sys.stdin.read())
    if not prompt.strip():
        print("baton: empty prompt", file=sys.stderr)
        return 2
    try:
        run = Runner().start(
            args.agent,
            prompt,
            cwd=args.cwd,
            session=args.session,
            timeout=args.timeout,
            model=args.model,
            approve=None if args.no_approve else "--approve-all",
        )
    except (AcpxMissing, CwdMissing) as missing:
        print(f"baton: {missing}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(run.to_dict()))
    else:
        if run.answer:
            print(run.answer)
        print(f"baton: {run.id} · {run.agent} · {run.kind} (exit {run.rc})")
        if run.reason:
            print(f"baton: {run.reason}")
    return run.rc


def _status(args) -> int:
    run_id, run = RunStore().load(args.run)
    if args.json:
        print(json.dumps(dict(run.to_dict(), id=run_id)))
        return 0
    print(f"run      {run_id}")
    print(f"agent    {run.agent} · session {run.session}")
    print(f"cwd      {run.cwd}")
    print(f"result   {run.kind} (exit {run.rc})")
    if run.reason:
        print(f"reason   {run.reason}")
    if run.usage.get("used"):
        line = f"usage    {run.usage['used']} of {run.usage.get('size', 0)}"
        if run.usage.get("cost"):
            line += f" · {run.usage['cost']:.4f} {run.usage.get('currency', 'USD')}"
        print(line)
    if run.model:
        print(f"model    {run.model}")
    return 0


def _handoff(args) -> int:
    store = RunStore()
    run_id, run = store.load(args.run)
    if not run.failed and not args.force:
        print("baton: that run succeeded; pass --force to hand it off anyway", file=sys.stderr)
        return 2
    if run.kind in ("no-session", "auth"):
        print(f"baton: run {run_id} stopped with {run.kind}; the agent never opened a session", file=sys.stderr)
        return 4
    directory = store.dir(run_id)
    acpx = Acpx()
    acpx.close(run.agent, run.cwd, run.session)
    archive_path = directory / "session.json"
    exported = acpx.export(run.agent, run.cwd, run.session, archive_path)
    if exported.returncode != 0:
        print(f"baton: export failed (exit {exported.returncode}) {exported.stderr.strip()[:300]}", file=sys.stderr)
        return 1
    brief = Brief(SessionArchive.from_file(archive_path), run, args.next)
    brief_path = directory / "HANDOFF.md"
    brief_path.write_text(brief.text())
    print(brief_path)
    if args.no_launch:
        print(f"baton: handoff written, {args.to} not started")
        return 0
    try:
        next_run = Runner().start(
            args.to,
            brief_path.read_text() + "\nRead the handoff above and continue the task.",
            cwd=run.cwd,
            session=f"{args.to}-handoff-{run_id}",
            handoff_from=run_id,
        )
    except AcpxMissing as missing:
        print(f"baton: {missing}", file=sys.stderr)
        return 1
    shutil.copyfile(brief_path, store.dir(next_run.id) / "HANDOFF.md")
    print(f"baton: {next_run.id} · {next_run.agent} · {next_run.kind} (exit {next_run.rc})")
    return next_run.rc


if __name__ == "__main__":
    raise SystemExit(main())
