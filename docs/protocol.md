# Protocol

fleet-brain is the reference implementation of this protocol. The numbers below are the ones the code enforces.

## Why the protocol is small

Agents working in parallel on the same work do three expensive things:

1. They re-read the whole history on every run.
2. They repeat a mistake that another agent already hit.
3. They contradict a decision a human already made, or they invent an approval.

The fix is not a larger memory. It is a smaller one, with a written rule for what may be read and what may be written.

## The loop

Before work, an agent reads exactly three files:

- `DECISIONS.md`
- `projects/<name>/INDEX.md`
- `projects/<name>/STATUS.md`

It does not read other projects, old handoffs, the lessons archive, or a chat log.

After work, the same agent:

1. Rewrites that project's `STATUS.md` (about ten lines).
2. Writes one handoff for the next agent.
3. Appends a lesson only if the run earned one.

Progress is the status file. A message whose only purpose is "are you done?" is a protocol violation. `fleet lint` flags it (`progress-ping`).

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

## Approval

Only a human's own words are approval.

- `fleet decide` refuses to write unless `--human-approved` is passed. That flag is the human at the keyboard attesting that the sentence is theirs.
- The MCP tool `record_decision` refuses unless `human_approved` is true.
- Status, handoffs, and lessons are rejected if they contain phrases such as "the owner agreed", "human approved", or "owner signed off".
- `fleet lint` reports the same phrases as `fake-approval` when they were written by hand.

The flag is an attestation, not a proof. A host that lets a model set `human_approved=true` without a person confirming the sentence has stepped outside the protocol. Signed decisions are on the roadmap because of that gap.

Superseded decisions stay in the file. The heading changes from `active` to `superseded by D-00N`. The sentence is not deleted, and the id is not reused.

## Intent brief

Before acting on a short or vague request, the agent writes itself a brief:

| Field | Meaning |
| --- | --- |
| task | The request, restated as a concrete action |
| deeper intent | What the human is actually trying to get |
| context | Which decisions and status lines constrain it |
| constraints | Rules that would make a plausible action wrong |
| done when | The observable end state |
| output | The artifact the run will produce |
| out of scope | Nearby work that this run will not do |
| clarifying question | Empty, or one question |

At most one question, and only when a wrong guess would change the outcome. Otherwise the agent proceeds. `fleet brief` asks Grok for this shape and then keeps only the first question if the model returned several.

## Files

The vault is ordinary Markdown. Obsidian can open the folder as a vault. Handoffs carry a small frontmatter block; nothing else depends on a plugin.

### `DECISIONS.md`

```markdown
## D-001 · 2026-03-02 · active · topic: publish-day

Publish pebble-docs on Tuesdays only.

## D-002 · 2026-04-09 · superseded by D-003 · topic: theme

Use a dark theme for pebble-docs.
```

- Ids are `D-` plus at least three digits, allocated from one plus the highest id already in the file.
- A topic is optional. Two **active** decisions with the same topic are a contradiction (`topic-conflict`).
- A `superseded by` target that does not exist is `dangling-supersede`.
- A fenced code block is ignored, so a template can show the format without creating a decision.

### `projects/<name>/INDEX.md`

What the project is, which agents own what, and the schedule. This is the contract. It is short on purpose.

Project names match `^[a-z][a-z0-9-]{0,40}$`.

### `projects/<name>/STATUS.md`

About ten lines. The writer refuses a file longer than 12 lines. Lint warns above that if a human edited it by hand.

The file always has a line:

```text
Updated: YYYY-MM-DD by <agent>
```

That date is the staleness clock.

### `projects/<name>/LESSONS.md`

At most 40 lines, counting every line. One lesson is one bullet:

```text
- 2026-12-04 · beacon · Checking links before a rewrite avoided a second draft.
```

Past the limit, hygiene flags `lessons-over-limit` and does not call a model. `fleet condense` copies the full file to `lessons-archive/LESSONS-YYYYMMDDTHHMMSS.md`, asks Grok for the bullets worth keeping, and writes a file that fits.

### `projects/<name>/handoffs/`

One file per handoff:

```text
YYYY-MM-DDTHHMM-<from>-to-<to>.md
```

The note itself is at most 20 lines. `handoffs/archive/` holds what hygiene moved.

## Hygiene

`fleet hygiene` is deterministic. It does not call Grok.

A live handoff is archived when either of these is true:

- `(today - file date).days > 14` (older than 14 days), or the filename has no `YYYY-MM-DD` prefix
- after sorting newest-first by `(date, filename)`, its index is 20 or more (beyond the newest 20)

Both rules apply. Twenty recent files stay. A file from last month is archived even if it is the only one.

Status is stale when `(today - Updated date).days >= 7`, or when the Updated line is missing. Hygiene and lint report it. They do not rewrite the file.

`--dry-run` prints the same plan and moves nothing. The MCP `hygiene` tool defaults to a dry run; the CLI applies unless `--dry-run` is set.

## Lint versus audit

`fleet lint` is structural and offline:

| Code | Meaning |
| --- | --- |
| `topic-conflict` | Two active decisions share a topic |
| `dangling-supersede` | `superseded by` names a missing id |
| `superseded-citation` | A project file cites a superseded id and not its replacement |
| `fake-approval` | An agent file uses an approval phrase |
| `unknown-decision` | A project file cites an id that is not in the file |
| `duplicate-decision` | Two active decisions have the same text |
| `stale-status` | Updated date is 7 or more days before the clock |
| `status-long` | STATUS.md is over 12 lines |
| `lessons-over-limit` | LESSONS.md is over 40 lines |
| `pending-archive` | A handoff should already have been archived |
| `progress-ping` | A handoff asks for progress |
| `undated-handoff` | Filename has no date |
| `missing-file` / `missing-status` / `missing-lessons` | A required file is gone |
| `symlink-project` | A symlinked project directory was ignored |

Exit code is 1 when any finding is an error. `--strict` also fails on warnings.

`fleet audit` is the semantic pass. It sends Grok `DECISIONS.md`, each project's `INDEX.md` and `STATUS.md`, and the three newest handoffs. It does not send lessons or the archive. Each file is clipped at 4000 characters. Citations that are not in that packet are marked as outside it. Use audit for "the status describes Monday publishing while the decision says Tuesday." Lint will not catch that, and it should not pretend to.

## Context and tokens

`fleet context <project>` prints the three files and a token estimate of `ceil(characters / 4)`. That is a rough ceiling, not a tokenizer. The point of the estimate is to make a bloated decision file visible.

Grok calls use `reasoning_effort=low` for brief, ask, and condense, and `medium` for audit. `grok-4.7` defaults to `high` on the API; this project turns that down because the protocol is supposed to spend fewer tokens, not more. Set `FLEET_REASONING_EFFORT` to override.

## What an agent may not do

- Read the vault to "get oriented."
- Delete or silently rewrite a decision.
- Treat another agent's summary as approval.
- Write a handoff that only asks for status.
- Condense lessons by dropping lines from the bottom without archiving the full file. That path is `fleet condense`, and it archives first.

## Clock

Library calls take an explicit date where it matters. The CLI uses today in UTC, or `FLEET_TODAY` / `FLEET_CLOCK`, or `--as-of` on `lint`, `hygiene`, `context`, and `audit`. The example vault is written so `fleet lint --vault examples/vault --as-of 2026-12-04` is clean. A later real today will correctly flag those status files as stale. That is the protocol working.
