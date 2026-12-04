"""Deterministic hygiene. No model calls.

Archives handoffs older than 14 days, or outside the newest 20.
Flags stale STATUS files and LESSONS.md files past the line limit.
Condensing lessons is `fleet condense` (Grok), on purpose: this command must be
safe to run in CI and on a plane.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fleet_brain.clock import today
from fleet_brain.errors import VaultError
from fleet_brain.records import handoff_date, lessons_over_limit, list_handoffs, parse_updated
from fleet_brain.report import Finding
from fleet_brain.rules import (
    HANDOFF_KEEP_NEWEST,
    HANDOFF_MAX_AGE_DAYS,
    LESSONS_MAX_LINES,
    STATUS_STALE_DAYS,
    line_count,
)
from fleet_brain.vault import list_projects, project_dir, read_text, rel


@dataclass(frozen=True)
class Move:
    source: Path
    dest: Path


@dataclass(frozen=True)
class Plan:
    moves: list[Move]
    flags: list[Finding]


def _unique_dest(path: Path) -> Path:
    if not path.exists():
        return path
    number = 2
    while True:
        candidate = path.with_name(f"{path.stem}-{number}{path.suffix}")
        if not candidate.exists():
            return candidate
        number += 1


def _project_names(vault: Path, project: str | None) -> list[str]:
    if project is None:
        return list_projects(vault)
    # Validate, then return just that one.
    project_dir(vault, project)
    return [project]


def plan(vault: Path, *, on: date | None = None, project: str | None = None) -> Plan:
    on = on or today()
    moves: list[Move] = []
    flags: list[Finding] = []
    for name in _project_names(vault, project):
        folder = project_dir(vault, name)
        moves.extend(_handoff_moves(vault, folder, on, flags))
        _status_flag(vault, folder, name, on, flags)
        _lessons_flag(vault, folder, name, flags)
    flags.sort()
    return Plan(moves=moves, flags=flags)


def _handoff_moves(vault: Path, folder: Path, on: date, flags: list[Finding]) -> list[Move]:
    files = list_handoffs(folder)
    ranked = sorted(
        files, key=lambda path: (handoff_date(path) or date.min, path.name), reverse=True
    )
    moves: list[Move] = []
    archive = folder / "handoffs" / "archive"
    for index, path in enumerate(ranked):
        stamped = handoff_date(path)
        if stamped is None:
            flags.append(
                Finding(
                    "warning",
                    "undated-handoff",
                    rel(vault, path),
                    "filename does not start with YYYY-MM-DD; hygiene will archive it",
                )
            )
            too_old = True
        else:
            too_old = (on - stamped).days > HANDOFF_MAX_AGE_DAYS
        beyond = index >= HANDOFF_KEEP_NEWEST
        if not too_old and not beyond:
            continue
        dest = _unique_dest(archive / path.name)
        moves.append(Move(source=path, dest=dest))
    return moves


def _status_flag(vault: Path, folder: Path, name: str, on: date, flags: list[Finding]) -> None:
    path = folder / "STATUS.md"
    relative = f"projects/{name}/STATUS.md"
    if not path.is_file():
        flags.append(Finding("error", "missing-status", relative, "STATUS.md is missing"))
        return
    updated = parse_updated(read_text(path))
    if updated is None:
        flags.append(
            Finding(
                "warning",
                "status-undated",
                relative,
                "no `Updated: YYYY-MM-DD` line; cannot tell if this status is stale",
            )
        )
        return
    age = (on - updated).days
    if age >= STATUS_STALE_DAYS:
        flags.append(
            Finding(
                "warning",
                "stale-status",
                relative,
                f"updated {updated.isoformat()} is {age} days before {on.isoformat()} "
                f"(window {STATUS_STALE_DAYS})",
            )
        )


def _lessons_flag(vault: Path, folder: Path, name: str, flags: list[Finding]) -> None:
    path = folder / "LESSONS.md"
    relative = f"projects/{name}/LESSONS.md"
    if not path.is_file():
        flags.append(Finding("error", "missing-lessons", relative, "LESSONS.md is missing"))
        return
    text = read_text(path)
    if lessons_over_limit(text):
        flags.append(
            Finding(
                "warning",
                "lessons-over-limit",
                relative,
                f"{line_count(text)} lines (limit {LESSONS_MAX_LINES}). Run fleet condense.",
            )
        )


def apply(vault: Path, *, dry_run: bool, on: date | None = None, project: str | None = None) -> str:
    planned = plan(vault, on=on, project=project)
    mode = "dry-run" if dry_run else "apply"
    if not dry_run:
        for move in planned.moves:
            if not move.source.is_file():
                raise VaultError(
                    f"Handoff disappeared before it could be archived: {move.source.name}"
                )
            move.dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(move.source), str(move.dest))
    return render(vault, planned, mode=mode, on=on or today())


def render(vault: Path, planned: Plan, *, mode: str, on: date) -> str:
    lines = [f"hygiene mode={mode} as-of={on.isoformat()}"]
    lines.append(f"archive {len(planned.moves)}")
    for move in planned.moves:
        lines.append(f"  {rel(vault, move.source)} -> {rel(vault, move.dest)}")
    lines.append(f"flag {len(planned.flags)}")
    for flag in planned.flags:
        lines.append(f"  {flag.format()}")
    return "\n".join(lines) + "\n"
