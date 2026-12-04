"""Templates for `fleet init` and `fleet new`. Plain Markdown, Obsidian-friendly."""

from __future__ import annotations

from pathlib import Path

from fleet_brain.clock import today
from fleet_brain.errors import VaultError
from fleet_brain.rules import PROJECT_RE
from fleet_brain.vault import MARKER, is_vault, projects_root, write_text

DECISIONS_TEMPLATE = """\
---
type: decisions
---

# Decisions

Standing decisions, in the human's own words. Agents do not add lines here.
A superseded line stays, marked, and is never deleted. Silence is not approval.

An agent records a line only when a human attests it (`fleet decide --human-approved`,
or the MCP tool with `human_approved=true`). Copy the human's sentence. Do not improve it.

```
## D-001 · 2026-01-01 · active · topic: example-topic

One short sentence in your own words.
```

Topics are optional. Two active decisions with the same topic are a contradiction.
"""

VAULT_README = """\
# Vault

Agents: do not read this file during a task. Read `DECISIONS.md`, then the project's
`INDEX.md` and `STATUS.md`. Nothing else.

Humans: this folder is the shared brain. Open it in Obsidian if you like. The protocol
is the product; the files are the database.

- `fleet decide --human-approved` is how a decision gets in.
- `fleet new <project>` adds a project.
- `fleet hygiene` archives old handoffs. `fleet condense <project>` shortens lessons with Grok.
"""

ARCHIVE_HANDOFF_README = """\
# Archive

`fleet hygiene` moves handoffs here when they are older than 14 days, or when they fall
outside the newest 20. Nothing in here is required reading.
"""

LESSONS_ARCHIVE_README = """\
# Lessons archive

`fleet condense` writes a full copy of `LESSONS.md` here before replacing it with a
shorter version from Grok.
"""


def _index(name: str, summary: str, agents: list[tuple[str, str]]) -> str:
    if agents:
        agent_lines = "\n".join(f"- {agent} — {role}" for agent, role in agents)
    else:
        agent_lines = "- (add each agent: name and what it owns)"
    return f"""\
---
type: project
name: {name}
---

# {name}

{summary}

## Owners

- The human owner. Only their words in `DECISIONS.md` approve a change.

## Agents

{agent_lines}

## Schedule

- Before work: `DECISIONS.md`, this file, and `STATUS.md`. Nothing else.
- After work: update `STATUS.md`, write a handoff, add a lesson if one was earned.

## Rules for this project

Do not message another agent only to ask progress. Read `STATUS.md`.
Do not publish, ship, or change a standing decision unless this project's status
cites an active decision that says so.
"""


def _status(name: str, on: str) -> str:
    return f"""\
# Status · {name}

Updated: {on} by human

- State: scaffolded, no work yet.
- Next: replace this note after the first real run.
- Decisions in force: none yet.
"""


def _lessons(name: str, on: str) -> str:
    return f"""\
# Lessons · {name}

Kept under 40 lines. `fleet condense` archives a full copy and asks Grok for a shorter file.

- {on} · human · No lessons yet. Replace this line after the first real run.
"""


def create_project(
    vault: Path,
    name: str,
    summary: str,
    agents: list[tuple[str, str]] | None = None,
) -> Path:
    if not PROJECT_RE.fullmatch(name):
        raise VaultError(
            "Project names use lowercase letters, numbers, and hyphens, and start with a letter."
        )
    if not is_vault(vault):
        raise VaultError("Not a fleet vault. Run `fleet init` first.")
    root = projects_root(vault)
    dest = root / name
    if dest.exists():
        raise VaultError(f"Project {name!r} already exists.")
    on = today().isoformat()
    dest.mkdir(parents=True)
    write_text(dest / "INDEX.md", _index(name, summary.strip(), agents or []))
    write_text(dest / "STATUS.md", _status(name, on))
    write_text(dest / "LESSONS.md", _lessons(name, on))
    (dest / "handoffs" / "archive").mkdir(parents=True)
    (dest / "lessons-archive").mkdir(parents=True)
    write_text(dest / "handoffs" / "archive" / "README.md", ARCHIVE_HANDOFF_README)
    write_text(dest / "lessons-archive" / "README.md", LESSONS_ARCHIVE_README)
    return dest


def init_vault(path: Path) -> Path:
    path = path.expanduser().resolve()
    if is_vault(path):
        raise VaultError(f"{path} is already a fleet vault.")
    if path.exists() and any(child for child in path.iterdir() if child.name != ".git"):
        raise VaultError(f"{path} is not empty. Choose a new directory.")
    path.mkdir(parents=True, exist_ok=True)
    write_text(path / MARKER, "version: 1\n")
    write_text(path / "DECISIONS.md", DECISIONS_TEMPLATE)
    write_text(path / "README.md", VAULT_README)
    create_project(
        path,
        "example",
        "Replace this sentence. Say what the project is, in two lines at most.",
        agents=[
            ("quill", "drafts"),
            ("beacon", "checks"),
            ("ledger", "records project notes, never decisions"),
        ],
    )
    return path
