"""Parse and append DECISIONS.md. Superseded lines are marked, never deleted."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fleet_brain.clock import today
from fleet_brain.errors import VaultError
from fleet_brain.rules import DECISION_ID_RE, TOPIC_RE, check_topic, one_line
from fleet_brain.vault import read_text, write_text

# Heading shape, outside fenced code blocks:
# ## D-001 · 2026-03-02 · active · topic: publish-day
# ## D-002 · 2026-04-09 · superseded by D-003 · topic: theme
HEADING = re.compile(
    r"^## (D-\d{3,}) · (\d{4}-\d{2}-\d{2}) · "
    r"(active|superseded by D-\d{3,})"
    r"(?: · topic: ([a-z][a-z0-9-]{0,40}))?"
    r"\s*$"
)


@dataclass(frozen=True)
class Decision:
    id: str
    on: date
    text: str
    topic: str
    superseded_by: str

    @property
    def active(self) -> bool:
        return not self.superseded_by


@dataclass(frozen=True)
class DecisionFile:
    decisions: list[Decision]
    problems: list[str]


def _outside_fences(text: str) -> list[tuple[int, str]]:
    """Return (lineno, line) pairs that are not inside a ``` fence."""
    fence = False
    rows: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if line.startswith("```"):
            fence = not fence
            continue
        if not fence:
            rows.append((lineno, line))
    return rows


def parse_decisions(text: str) -> DecisionFile:
    rows = _outside_fences(text)
    decisions: list[Decision] = []
    problems: list[str] = []
    index = 0
    while index < len(rows):
        lineno, line = rows[index]
        if not line.startswith("## D-"):
            index += 1
            continue
        match = HEADING.match(line)
        if match is None:
            problems.append(f"line {lineno}: decision heading is not in the protocol format")
            index += 1
            continue
        try:
            parsed_date = date.fromisoformat(match.group(2))
        except ValueError:
            problems.append(f"line {lineno}: {match.group(1)} has an invalid date")
            index += 1
            continue
        body: list[str] = []
        index += 1
        while index < len(rows) and not rows[index][1].startswith("## "):
            body.append(rows[index][1])
            index += 1
        status = match.group(3)
        superseded_by = "" if status == "active" else status.removeprefix("superseded by ")
        topic = match.group(4) or ""
        if topic and not TOPIC_RE.fullmatch(topic):
            problems.append(f"line {lineno}: topic {topic!r} is not a valid slug")
        text_body = "\n".join(body).strip()
        if not text_body:
            problems.append(f"line {lineno}: {match.group(1)} has no text")
        decisions.append(
            Decision(
                id=match.group(1),
                on=parsed_date,
                text=text_body,
                topic=topic,
                superseded_by=superseded_by,
            )
        )
    seen: set[str] = set()
    for decision in decisions:
        if decision.id in seen:
            problems.append(f"duplicate decision id {decision.id}")
        seen.add(decision.id)
    return DecisionFile(decisions=decisions, problems=problems)


def format_id(number: int) -> str:
    if number < 1000:
        return f"D-{number:03d}"
    return f"D-{number}"


def next_id(decisions: list[Decision]) -> str:
    highest = 0
    for decision in decisions:
        if DECISION_ID_RE.fullmatch(decision.id):
            highest = max(highest, int(decision.id.split("-", 1)[1]))
    return format_id(highest + 1)


def render_heading(decision_id: str, on: date, superseded_by: str, topic: str) -> str:
    status = "active" if not superseded_by else f"superseded by {superseded_by}"
    topic_bit = f" · topic: {topic}" if topic else ""
    return f"## {decision_id} · {on.isoformat()} · {status}{topic_bit}"


def _map_outside_fences(text: str, transform) -> str:
    fence = False
    out: list[str] = []
    for line in text.splitlines():
        if line.startswith("```"):
            fence = not fence
            out.append(line)
            continue
        out.append(line if fence else transform(line))
    rendered = "\n".join(out)
    if text.endswith("\n") or rendered:
        rendered += "\n"
    return rendered


def mark_superseded(text: str, old_id: str, new_id: str) -> str:
    found = False

    def transform(line: str) -> str:
        nonlocal found
        match = HEADING.match(line)
        if match is None or match.group(1) != old_id:
            return line
        found = True
        topic = match.group(4) or ""
        return render_heading(old_id, date.fromisoformat(match.group(2)), new_id, topic)

    updated = _map_outside_fences(text, transform)
    if not found:
        raise VaultError(f"No decision {old_id} to supersede.")
    return updated


def load(vault: Path) -> tuple[str, DecisionFile]:
    path = vault / "DECISIONS.md"
    if not path.is_file():
        raise VaultError("Missing DECISIONS.md.")
    text = read_text(path)
    return text, parse_decisions(text)


def add_decision(
    vault: Path,
    sentence: str,
    *,
    topic: str = "",
    supersedes: str = "",
    on: date | None = None,
) -> Decision:
    """Append a decision. The caller must already have checked human attestation."""
    sentence = one_line(sentence)
    if not sentence:
        raise VaultError("A decision needs the human's sentence.")
    if len(sentence) > 400:
        raise VaultError("Decisions stay short (400 characters). Split the thought or cut it.")
    topic = check_topic(topic)
    if supersedes and not DECISION_ID_RE.fullmatch(supersedes):
        raise VaultError("--supersedes must look like D-001.")
    text, parsed = load(vault)
    if parsed.problems:
        raise VaultError(
            "DECISIONS.md has format problems. Fix them before adding a line: "
            + "; ".join(parsed.problems)
        )
    by_id = {item.id: item for item in parsed.decisions}
    inherited = topic
    if supersedes:
        target = by_id.get(supersedes)
        if target is None:
            raise VaultError(f"Cannot supersede {supersedes}: no such decision.")
        if not target.active:
            raise VaultError(f"{supersedes} is already superseded by {target.superseded_by}.")
        if not inherited:
            inherited = target.topic
    new_id = next_id(parsed.decisions)
    if supersedes:
        text = mark_superseded(text, supersedes, new_id)
    decision = Decision(
        id=new_id,
        on=on or today(),
        text=sentence,
        topic=inherited,
        superseded_by="",
    )
    block = render_heading(decision.id, decision.on, "", decision.topic) + "\n\n" + sentence + "\n"
    if not text.endswith("\n"):
        text += "\n"
    write_text(vault / "DECISIONS.md", text + "\n" + block)
    return decision
