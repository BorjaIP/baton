# Baton

![baton: knowledge crosses the gap, nothing else does](docs/images/hero.jpg)

Run a coding agent through [`acpx`](https://github.com/openclaw/acpx) and, when it dies, hand the
session to another harness.

## Why

You hit a usage limit mid-task, or the process dies, and the work stops because the context lived
in one terminal. Baton runs the agent through ACP, records what happened, and on failure exports
the session and writes a handoff another agent can continue from.

It is a wrapper, not a protocol: the transfer is a document, ACP is the pipe.

## Install

```bash
npm i -g acpx
pipx install git+https://github.com/BorjaIP/baton
```

That is the whole setup. `baton agents` shows what it found: the harness CLIs you have installed
(`agy`, `claude`, `codex`, `cursor-agent` or `agent`, `gemini`, `pi`, `opencode`, `copilot`, `droid`,
`kiro`) and any second account kept in its own folder, such as `~/.claude-work` or `~/.codex-2`, which
becomes the alias `claude-work` or `codex-2`. Each harness needs its own login first. Any other agent
name goes to `acpx` as it is.

## Use

```bash
baton run claude --text "fix the failing parser test" --cwd ~/repos/app
baton status
baton handoff --to codex --next "run the test suite first"
```

`baton run` exits with the agent's exit code, so a script can branch on it. `baton status` says
what happened: `ok`, `quota`, `auth`, `no-session`, `timeout`, `permission-denied`, `interrupted` or `error`.

`baton handoff` closes the acpx session, exports it, writes `HANDOFF.md` from the archive and starts
the next agent with it. `--no-launch` writes the handoff and stops there, and `--force` moves a run that
did not fail.

### Continue when the quota runs out

```bash
baton run claude --text "..." --fallback claude-work,codex
baton pool set main claude claude-work codex
baton run claude --text "..." --pool main
```

On a quota error the session goes to the next agent through a handoff, and the one that ran out is
skipped for an hour. Only quota errors do this: a timeout or an auth error stops the run. `--pool auto`
means every installed harness. `baton pool clear-cooldown` forgets the waits.

### Several agents at once

```bash
baton delegate --agents claude,codex,cursor --text "find the bug in src/parser.py" --isolate worktree
baton delegate --item "codex::write the tests" --item "claude::write the docs"
baton delegate --spec tasks.json --json
```

Each task is `{agent, prompt, name?, cwd?, model?, timeout?, fallback?, pool?, session?, approve?, worktree?}`.
Results come back together, in order, and one failure does not stop the rest. `--isolate worktree` gives
each task a detached worktree of `HEAD` in `../<repo>-worktrees/`. Uncommitted changes are not in it, and
baton neither merges nor removes it.

### Aliases

```bash
baton alias set claude-alt claude --env CLAUDE_CONFIG_DIR=~/.claude-alt
baton alias set fast codex --model gpt-5-mini
baton run codex@gpt-5 --text "..."
```

Aliases, pools and `cooldown_seconds` live in `~/.baton/config.json`. Nothing there is required.

## What the handoff holds

A JSON frontmatter under the `baton.handoff/v1` schema, then `Working on`, `State`, `Pointers`,
`Tools used`, `Next`. Everything in it comes from the exported
session and git, so it is the same document every time and no model has to write it. The contract,
and why ACP cannot carry a session across vendors, is in [`docs/handoff.md`](docs/handoff.md); a real
one is in [`examples/HANDOFF.md`](examples/HANDOFF.md).

## Hermes

```bash
hermes plugins install BorjaIP/baton#hermes
```

The plugin uses the library of the installed `baton` command, so do the install above first. It adds
`baton_agents`, `baton_configure`, `baton_run`, `baton_status`, `baton_handoff` and `baton_delegate`.

## Layout

```
src/baton/agents/    the acpx client, harness discovery, aliases, pools and cooldowns; no knowledge of runs
src/baton/runs/      the run record, its store and the runner that fills it
src/baton/handoff/   the session archive and the document built from it
src/baton/protocol.py  what one ACP message means, shared by the archive and the stream
src/baton/service.py   the one entry point the CLI and the plugin share
src/baton/failover.py  what happens on a quota error
src/baton/delegation.py  parallel tasks and their worktrees
src/baton/cli.py     wiring only: argparse in, services out
hermes/              the plugin: six tools, no logic of its own, plus plugin.json for other hosts
docs/                the handoff contract, and the standards it was measured against
examples/            a real HANDOFF.md, empty sections included
tests/               one file per module, plus the layout rules
```

Each folder answers one word of the product: an agent, a run, a handoff. Nothing crosses sideways,
so the only file that knows `acpx` exists is `agents/acpx.py`. `repo-rules.json` says which folders
may not import each other and `tests/test_layout.py` makes the import fail, along with the 300-line
cap and the comment ban:

```bash
python3 -m unittest discover -s tests -t .
```

## License

MIT
