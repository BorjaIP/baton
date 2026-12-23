from __future__ import annotations

import argparse

from . import VERSION


def build() -> argparse.ArgumentParser:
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
    run.add_argument("--fallback", help="comma-separated agents to try when the quota runs out")
    run.add_argument("--pool", help="pool name, comma-separated agents, or auto for everything installed")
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
    handoff.add_argument("--model")
    handoff.add_argument("--timeout", type=float)
    handoff.add_argument("--no-approve", action="store_true")
    handoff.add_argument("--json", action="store_true")

    delegate = commands.add_parser("delegate", help="run parallel tasks across agents")
    delegate.add_argument("--spec", help="JSON file of task definitions")
    delegate.add_argument("--item", action="append", help="AGENT::PROMPT task item")
    delegate.add_argument("--agents", help="comma-separated agents sharing one prompt")
    delegate.add_argument("--task", help="file with the prompt, defaults to stdin")
    delegate.add_argument("--text", help="prompt inline")
    delegate.add_argument("--cwd", default=".")
    delegate.add_argument("--timeout", type=float)
    delegate.add_argument("--max-workers", type=int, default=4)
    delegate.add_argument("--isolate", choices=("none", "worktree"), default="none")
    delegate.add_argument("--fallback")
    delegate.add_argument("--pool")
    delegate.add_argument("--json", action="store_true")

    agents = commands.add_parser("agents", help="list harnesses, aliases, pools, and cooldowns")
    agents.add_argument("--json", action="store_true")

    alias = commands.add_parser("alias", help="manage agent aliases")
    alias_cmd = alias.add_subparsers(dest="alias_command", required=True)
    alias_list = alias_cmd.add_parser("list")
    alias_list.add_argument("--json", action="store_true")
    alias_set = alias_cmd.add_parser("set")
    alias_set.add_argument("name")
    alias_set.add_argument("harness")
    alias_set.add_argument("--model")
    alias_set.add_argument("--command", dest="raw_command", help="raw ACP command, replaces the stock one")
    alias_set.add_argument("--env", action="append", default=[], metavar="KEY=VALUE")
    alias_rm = alias_cmd.add_parser("rm")
    alias_rm.add_argument("name")

    pool = commands.add_parser("pool", help="manage failover pools and cooldowns")
    pool_cmd = pool.add_subparsers(dest="pool_command", required=True)
    pool_list = pool_cmd.add_parser("list")
    pool_list.add_argument("--json", action="store_true")
    pool_set = pool_cmd.add_parser("set")
    pool_set.add_argument("name")
    pool_set.add_argument("targets", nargs="+")
    pool_rm = pool_cmd.add_parser("rm")
    pool_rm.add_argument("name")
    pool_clear = pool_cmd.add_parser("clear-cooldown")
    pool_clear.add_argument("target", nargs="?")
    return parser
