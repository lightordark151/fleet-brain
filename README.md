# fleet-brain

**An operating system for a fleet of AI agents that share one small, disciplined brain.**

[![CI](https://github.com/lightordark151/fleet-brain/actions/workflows/ci.yml/badge.svg)](https://github.com/lightordark151/fleet-brain/actions/workflows/ci.yml)

Plain Markdown. A written protocol. Grok where judgment is actually required. No vector database.

Agents that work in parallel on the same projects waste tokens, repeat mistakes, and contradict decisions unless they share a brain that is deliberately too small to ramble in. fleet-brain is that brain: a vault any agent can read before work and update after, plus a CLI and an MCP server that refuse the moves that make a fleet incoherent.

## Why

Three failure modes show up as soon as more than a couple of agents share a task:

- **Token waste.** Every agent re-reads the whole history, including other projects and last month's handoffs, to answer "where are we?"
- **Repeated mistakes.** The lesson lived in a chat that the next agent never saw.
- **Contradictions.** One agent publishes on Monday. A decision from last month said Tuesday. A third agent writes "the owner agreed" and treats that as permission.

The countermeasure is not more memory. It is a rule: before work, read three files; after work, update status and leave a handoff; only a human's own sentence is approval.

## Built with Grok

Grok is not a slogan on the README. The deterministic half of the tool never calls a model, so it can run in CI. The half that needs judgment calls the [xAI API](https://docs.x.ai).

| Command | What Grok does | API |
| --- | --- | --- |
| `fleet brief` | Writes an intent brief before a vague request is acted on | Structured output |
| `fleet ask` | Answers from the three-file context only, with citations | Structured output |
| `fleet condense` | Shortens `LESSONS.md` after the full file is archived | Structured output |
| `fleet audit` | Reviews decisions against status and handoffs for drift | Structured output |
| `examples/demo_day.py` | Drives a three-agent day through tool calls | Tool calling |
| `init`, `context`, `status`, `handoff`, `lesson`, `decide`, `hygiene`, `lint` | No model. The rules are code. | — |

- Endpoint: `https://api.x.ai/v1` (OpenAI-compatible). Client: the official `openai` Python SDK.
- Default model: **`grok-4.7`**. Override with `FLEET_MODEL`.
- Key: `XAI_API_KEY` from the environment. It is never written to disk, logged, or given a default. If it is missing, those commands exit with an error that says so. Everything else still runs.
- `grok-4.7` reasons at `high` effort unless told otherwise. Brief, ask, and condense use `low`. Audit uses `medium`. Set `FLEET_REASONING_EFFORT` to override. The protocol exists to spend fewer tokens.
- Answers and audits drop citations that are not in the packet that was sent. A model that "remembers" a lesson file it was not given does not get to cite it.

## The protocol

```mermaid
flowchart TD
  req[Human request] --> vague{Short or vague?}
  vague -->|yes| brief[Grok writes an intent brief]
  vague -->|no| read[Read DECISIONS plus INDEX plus STATUS]
  brief --> gap{Would one question change the outcome?}
  gap -->|yes| askh[Ask that one question and stop]
  gap -->|no| read
  read --> work[Do the work]
  work --> status[Update STATUS]
  status --> hand[Write a handoff]
  hand --> lesson{A lesson worth keeping?}
  lesson -->|yes| lessons[Append LESSONS]
  lesson -->|no| done[Stop]
  lessons --> done
  human[Human writes DECISIONS] -.-> read
```

Standing rules, all enforced in code as well as in [docs/protocol.md](docs/protocol.md):

- Superseded decisions are marked and kept. They are never deleted.
- Handoffs older than 14 days, or outside the newest 20, go to `handoffs/archive/`.
- `LESSONS.md` stays at or under 40 lines. Condensing is a Grok command; hygiene only flags the overflow.
- A status file whose `Updated:` date is 7 or more days old is flagged.
- "The owner agreed" in an agent file is not approval. `fleet decide` and the MCP tool both refuse to touch `DECISIONS.md` without an explicit human attestation.

## Quickstart

```bash
python -m pip install -e ".[dev]"
fleet init /tmp/fleet-vault
fleet context example --vault /tmp/fleet-vault
fleet decide --text "Publish notes on Tuesdays only." \
  --topic publish-day --human-approved --vault /tmp/fleet-vault
fleet status example \
  --set "- State: Tuesday draft is started." --agent quill \
  --vault /tmp/fleet-vault
fleet handoff example --from quill --to beacon \
  --note "Draft is ready for a link check." --vault /tmp/fleet-vault
fleet lint --vault /tmp/fleet-vault
fleet hygiene --dry-run --vault /tmp/fleet-vault
pytest -q
python examples/demo_day.py --offline
```

`context` prints the three files an agent is allowed to read, plus a rough token estimate (characters ÷ 4, rounded up). The demo copies `examples/vault` to a temp directory, runs a day for quill, beacon, and ledger, and ends with `decisions: unchanged`.

Grok commands, once `XAI_API_KEY` is exported:

```bash
fleet brief "ship the tuesday note" --project example --vault /tmp/fleet-vault
fleet ask "What day may we publish?" --project example --vault /tmp/fleet-vault
fleet condense example --vault /tmp/fleet-vault
fleet audit --vault /tmp/fleet-vault
python examples/demo_day.py   # Grok drives the tools
```

Open the vault folder in Obsidian if you want the graph view. The files are plain Markdown either way.

## CLI

| Command | Effect |
| --- | --- |
| `fleet init <dir>` | Scaffold a vault: `DECISIONS.md`, an `example` project, archive folders |
| `fleet new <project>` | Add a project (`INDEX`, `STATUS`, `LESSONS`, `handoffs/`) |
| `fleet context <project>` | Print the minimal context and a token estimate |
| `fleet status <project> [--set TEXT --agent NAME]` | Show or replace `STATUS.md` |
| `fleet handoff <project> --from A --to B --note TEXT` | Write a dated handoff |
| `fleet lesson <project> --text TEXT --agent NAME` | Append one lesson |
| `fleet decide --text TEXT --human-approved [--topic SLUG] [--supersedes D-001]` | Append a human decision |
| `fleet hygiene [--dry-run] [--project NAME] [--as-of YYYY-MM-DD]` | Archive handoffs, flag stale status and long lessons |
| `fleet lint [--strict] [--project NAME] [--as-of YYYY-MM-DD]` | Structural contradictions and staleness. Exit 1 on errors |
| `fleet condense <project> [--force]` | Grok condenses lessons; full copy goes to `lessons-archive/` |
| `fleet brief "<request>" [--project NAME]` | Grok writes an intent brief. At most one question |
| `fleet ask "<question>" --project NAME` | Grok answers from the three files, citing them |
| `fleet audit [--project NAME]` | Grok reviews decisions against status and recent handoffs |
| `fleet mcp` | MCP server on stdio |

Global flags: `--vault DIR` (or `FLEET_VAULT`, or the nearest parent that contains `.fleet-brain`). `FLEET_TODAY` and `FLEET_CLOCK` pin the clock for demos and tests.

`fleet lint` catches structure: two active decisions on one topic, a status file that still cites a superseded id, an approval phrase, a handoff that only asks for progress. `fleet audit` is for the drift lint cannot see, such as a status that describes Monday while the decision says Tuesday.

## MCP

Any host that speaks MCP (Cursor, Claude, a Grok bot, anything else) gets the same guardrails. `hygiene` defaults to a dry run. `record_decision` returns an error when `human_approved` is false. There is no other tool that writes `DECISIONS.md`.

```json
{
  "mcpServers": {
    "fleet-brain": {
      "command": "fleet",
      "args": ["mcp", "--vault", "/absolute/path/to/vault"],
      "env": {
        "XAI_API_KEY": "set-this-in-the-host-env-not-in-git"
      }
    }
  }
}
```

Do not commit a real key. If the host already has `XAI_API_KEY` in its environment, omit the `env` block.

Tools: `read_context`, `read_decisions`, `update_status`, `write_handoff`, `add_lesson`, `hygiene`, `brief`, `record_decision`.

## Layout

```text
src/fleet_brain/     CLI, vault, lint, hygiene, Grok client, MCP
docs/protocol.md     The spec, including the numbers the code enforces
examples/vault/      Two fictional projects, three fictional agents
examples/demo_day.py One day, offline or driven by Grok tool calls
tests/               pytest. The model is mocked. No key required.
```

The example names (pebble-docs, kite-status, quill, beacon, ledger) are fiction.

## Development

```bash
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest -q
fleet lint --vault examples/vault --as-of 2026-12-04
```

CI runs ruff and pytest on Python 3.10, 3.11, and 3.12. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

- Human decisions signed by a key the agents do not hold, so `human_approved` is a check instead of an attestation.
- A vault registry for several brains on one machine, still with a per-call read of three files.
- An Obsidian view that surfaces stale status without becoming a second source of truth.

Not planned: embeddings, a chat bus between agents, or a hosted memory service. The file is the database.

## License

[MIT](LICENSE). Copyright 2026 Hieu Phung.
