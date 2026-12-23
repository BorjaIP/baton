# The handoff

![relay](images/relay.jpg)

`baton handoff` closes the acpx session, exports it, writes `HANDOFF.md` and starts another agent
with it. This page says what that document contains and why nothing better exists yet.

## The contract

The file starts with JSON inside `---` delimiters, which is valid YAML too, so any language reads it
with a JSON parser and no dependency:

```
---
{"agent": "claude", "cost": 0.0260444, "created": "2026-12-12T10:37:39Z", "currency": "USD", "cwd": "/tmp/bt-c1", "exit": 0, "kind": "ok", "model": "claude-sonnet-5-5", "run": "20261212T113728-claude", "schema": "baton.handoff/v1", "session": "baton", "tokens_size": 1000000, "tokens_used": 15215}
---

# Handoff
```

The schema is published in [`handoff.schema.json`](handoff.schema.json); the code that writes it lives
in `src/baton/handoff/contract.py`, and a test fails if the two disagree. Thirteen required fields,
all flat: `schema`, `created`, `agent`, `session`, `run`, `kind`, `exit`, `cwd`, `tokens_used`,
`tokens_size`, `cost`, `currency`, `model`. One optional field, `handoff_from`, names the run this one
took over from; a document written before it existed still validates.

A consumer reads the frontmatter, decides whether the run is worth continuing (`kind`), and then
reads the body. A producer adds a field only by bumping the schema to `/v2`; `/v1` readers ignore
unknown keys, so both versions can live side by side.

## What the document holds

| Section | What goes in | Where it comes from |
|---|---|---|
| `Working on` | the first prompt of the session, and the latest one when it differs | the exported session, or the recorded events when the export fails |
| `State` | the last answers, capped at 4 000 characters | the exported session |
| `Pointers` | repo, branch, last three commits, changed files, touched files, usage, model | git and the run record |
| `Tools used` | tool titles in call order, capped at 18 | the exported session |
| `Next` | one instruction, `--next` or a default | the caller |

No model writes it. Two runs of the same session produce the same bytes, so the document can be
diffed and tested.

## Why a document and not a session

The Agent Client Protocol has session primitives, and every one of them is scoped to the agent that
created the session:

- `session/load` replays a conversation into the agent that owns it.
- `session/resume` reconnects to a stored session without replaying it, stabilised on 2026-04-22.
- `session/fork` (an RFD, same agent) copies a session to branch it without polluting the original.

None of them carries a session across vendors. Provider session ids belong to one adapter, so a
Claude id means nothing to Codex. acpx agrees: `sessions export` produces an archive the same agent
can import and resume, and `sessions import` refuses an archive exported by a different agent
(`assertExpectedAgentCommand` compares `agent_name`, `agent` and `state.agent_command`). The bytes
would transfer; the receiving agent still has no way to resume them.

So the portable artifact is text, and the evidence says text works. arXiv 2606.02875 measures
*handoff debt* across 75 tasks and 724 takeover runs per successor model: structured notes cut
median agent events by 20 to 59 % and prompt tokens by 42 to 63 % against a repository-only
takeover. A structured note is exactly what this document is.

## What the document must not contain

Credentials, tokens, cookies, or anything copied out of a `.env`. It is written to
`~/.baton/runs/<id>/HANDOFF.md` and it is then pasted into the next agent's prompt.
