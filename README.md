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

`acpx` needs at least one authenticated agent, and the names baton accepts are acpx's: `claude`, `codex`, `pi`, `gemini`, `cursor` and the rest.

## Use

```bash
baton run claude --text "fix the failing parser test" --cwd ~/repos/app
baton status
baton handoff --to codex --next "run the test suite first"
```

`baton run` exits with the agent's exit code, so a script can branch on it. `baton status` says
what happened: `ok`, `quota`, `auth`, `no-session`, `timeout`, `permission-denied`, `interrupted` or `error`.

`baton handoff` closes the acpx session, exports it, writes `HANDOFF.md` from the archive and starts
the next agent with it. `--no-launch` writes the handoff and stops before starting the next agent.

## What the handoff holds

A JSON frontmatter under the `baton.handoff/v1` schema, then `Working on`, `State`, `Pointers`,
`Tools used`, `Next`. Everything in it comes from the exported
session and git, so it is the same document every time and no model has to write it. The contract,
and why ACP cannot carry a session across vendors, is in [`docs/handoff.md`](docs/handoff.md); a real
one is in [`examples/HANDOFF.md`](examples/HANDOFF.md).

## Hermes

The `hermes/` folder is a plugin with three tools: `baton_run`, `baton_status`, `baton_handoff`.

```bash
hermes plugins install BorjaIP/baton#hermes
```

## Layout

```
src/baton/agents/    the acpx client: one class, one binary, no knowledge of runs
src/baton/runs/      the run record, its store and the runner that fills it
src/baton/handoff/   the session archive and the document built from it
src/baton/protocol.py  what one ACP message means, shared by the archive and the stream
src/baton/cli.py     wiring only: argparse in, services out
hermes/              the plugin: three tools, no logic of its own, plus plugin.json for other hosts
docs/                the handoff contract, and the standards it was measured against
examples/            a real HANDOFF.md, empty sections included
tests/               failures, store, runner, brief and the layout rules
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
