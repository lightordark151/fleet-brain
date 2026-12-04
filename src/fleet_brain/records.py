"""STATUS.md, handoffs, and LESSONS.md. The writes an agent is allowed to make."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from fleet_brain.clock import now, today
from fleet_brain.errors import VaultError
from fleet_brain.rules import (
    HANDOFF_NOTE_MAX_LINES,
    LESSONS_MAX_LINES,
    STATUS_MAX_LINES,
    assert_no_fake_approval,
    check_agent,
    line_count,
    one_line,
)
from fleet_brain.vault import project_dir, read_text, write_text

UPDATED = re.compile(r"^Updated:\s*(\d{4}-\d{2}-\d{2})\b", re.MULTILINE)
HANDOFF_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def parse_updated(text: str) -> date | None:
    match = UPDATED.search(text)
    if match is None:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def render_status(project: str, agent: str, body: str, on: date) -> str:
    check_agent(agent)
    kept = [line for line in body.splitlines() if not line.startswith("Updated:")]
    body = "\n".join(kept).strip()
    if not body:
        raise VaultError("Status text is empty.")
    assert_no_fake_approval(body)
    text = f"# Status · {project}\n\nUpdated: {on.isoformat()} by {agent}\n\n{body}\n"
    count = line_count(text)
    if count > STATUS_MAX_LINES:
        raise VaultError(
            f"STATUS.md must stay near 10 lines (got {count}; limit is {STATUS_MAX_LINES})."
        )
    return text


def set_status(
    vault: Path,
    project: str,
    body: str,
    agent: str,
    *,
    on: date | None = None,
) -> Path:
    folder = project_dir(vault, project)
    path = folder / "STATUS.md"
    write_text(path, render_status(project, agent, body, on or today()))
    return path


def list_handoffs(folder: Path) -> list[Path]:
    live = folder / "handoffs"
    if not live.is_dir():
        return []
    files = [
        path
        for path in live.iterdir()
        if path.is_file() and path.suffix == ".md" and path.name != "README.md"
    ]
    return sorted(files, key=lambda path: (handoff_date(path) or date.min, path.name))


def handoff_date(path: Path) -> date | None:
    match = HANDOFF_DATE.match(path.name)
    if match is None:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    number = 2
    while True:
        candidate = path.with_name(f"{stem}-{number}{suffix}")
        if not candidate.exists():
            return candidate
        number += 1


def write_handoff(
    vault: Path,
    project: str,
    from_agent: str,
    to_agent: str,
    note: str,
    *,
    at: datetime | None = None,
) -> Path:
    check_agent(from_agent)
    check_agent(to_agent)
    note = note.strip()
    if not note:
        raise VaultError("A handoff needs a note.")
    if line_count(note) > HANDOFF_NOTE_MAX_LINES:
        raise VaultError(
            f"Handoffs stay short ({line_count(note)} lines; limit is {HANDOFF_NOTE_MAX_LINES})."
        )
    assert_no_fake_approval(note)
    folder = project_dir(vault, project)
    moment = at or now()
    stamp = moment.strftime("%Y-%m-%dT%H%M")
    day = moment.date().isoformat()
    filename = f"{stamp}-{from_agent}-to-{to_agent}.md"
    path = _unique(folder / "handoffs" / filename)
    body = (
        "---\n"
        "type: handoff\n"
        f"project: {project}\n"
        f"from: {from_agent}\n"
        f"to: {to_agent}\n"
        f"date: {day}\n"
        "---\n"
        "\n"
        f"# Handoff · {day} · {from_agent} → {to_agent}\n"
        "\n"
        f"{note}\n"
    )
    write_text(path, body)
    return path


def lessons_path(vault: Path, project: str) -> Path:
    return project_dir(vault, project) / "LESSONS.md"


def render_lesson_bullet(on: date, agent: str, text: str) -> str:
    return f"- {on.isoformat()} · {agent} · {text}"


def add_lesson(
    vault: Path,
    project: str,
    text: str,
    agent: str,
    *,
    on: date | None = None,
) -> tuple[Path, str]:
    """Append one lesson. Returns (path, notice). Does not call Grok when over the limit."""
    check_agent(agent)
    lesson = one_line(text)
    if not lesson:
        raise VaultError("A lesson needs text.")
    if len(lesson) > 240:
        raise VaultError(
            "A lesson is one line, 240 characters at most. Cut it or it will not be read."
        )
    assert_no_fake_approval(lesson)
    path = lessons_path(vault, project)
    day = on or today()
    bullet = render_lesson_bullet(day, agent, lesson)
    if path.is_file():
        current = read_text(path)
    else:
        current = (
            f"# Lessons · {project}\n\n"
            "Kept under 40 lines. `fleet condense` archives a full copy and asks Grok "
            "for a shorter file.\n\n"
        )
    suffix = f" · {agent} · {lesson}"
    if any(line.endswith(suffix) for line in current.splitlines()):
        return path, "lesson already present"
    if not current.endswith("\n"):
        current += "\n"
    updated = current + bullet + "\n"
    write_text(path, updated)
    count = line_count(updated)
    if count > LESSONS_MAX_LINES:
        return path, (
            f"lesson recorded; LESSONS.md is {count} lines (limit {LESSONS_MAX_LINES}). "
            "Run `fleet condense`."
        )
    return path, "lesson recorded"


def lessons_over_limit(text: str) -> bool:
    return line_count(text) > LESSONS_MAX_LINES
