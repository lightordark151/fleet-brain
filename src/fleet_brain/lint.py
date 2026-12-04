"""Structural lint. Grok is not involved.

Catches missing files, stale status, lesson overflow, handoffs that hygiene
would archive, superseded decisions that are still cited as if current,
two active decisions on one topic, approval-laundering phrases, and handoffs
that only ask for progress.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from fleet_brain.decisions import Decision, DecisionFile, load
from fleet_brain.errors import VaultError
from fleet_brain.hygiene import plan as hygiene_plan
from fleet_brain.records import list_handoffs
from fleet_brain.report import Finding
from fleet_brain.rules import (
    APPROVAL_LAUNDRY,
    DECISION_CITE,
    PROGRESS_PING,
    STATUS_MAX_LINES,
    line_count,
)
from fleet_brain.vault import list_projects, project_dir, read_text, rel, symlink_projects


def lint(vault: Path, *, on: date | None = None, project: str | None = None) -> list[Finding]:
    findings: list[Finding] = []
    try:
        _text, parsed = load(vault)
    except VaultError as exc:
        return [Finding("error", "vault", "DECISIONS.md", str(exc))]
    for problem in parsed.problems:
        findings.append(Finding("error", "decision-format", "DECISIONS.md", problem))
    _decision_graph(parsed, findings)
    planned = hygiene_plan(vault, on=on, project=project)
    findings.extend(planned.flags)
    for move in planned.moves:
        findings.append(
            Finding(
                "warning",
                "pending-archive",
                rel(vault, move.source),
                "handoff should be archived; run `fleet hygiene`",
            )
        )
    for link_name in symlink_projects(vault):
        findings.append(
            Finding(
                "warning",
                "symlink-project",
                f"projects/{link_name}",
                "symlinked project directories are ignored",
            )
        )
    by_id = {item.id: item for item in parsed.decisions}
    for name in _names(vault, project):
        _project(vault, name, by_id, findings)
    findings.sort()
    return findings


def _names(vault: Path, project: str | None) -> list[str]:
    if project is None:
        return list_projects(vault)
    project_dir(vault, project)
    return [project]


def _decision_graph(parsed: DecisionFile, findings: list[Finding]) -> None:
    by_id = {item.id: item for item in parsed.decisions}
    topics: dict[str, list[str]] = {}
    texts: dict[str, str] = {}
    for decision in parsed.decisions:
        if decision.superseded_by and decision.superseded_by not in by_id:
            findings.append(
                Finding(
                    "error",
                    "dangling-supersede",
                    "DECISIONS.md",
                    f"{decision.id} is superseded by missing {decision.superseded_by}",
                )
            )
        elif decision.superseded_by:
            target = by_id[decision.superseded_by]
            if not target.active:
                findings.append(
                    Finding(
                        "warning",
                        "supersede-chain",
                        "DECISIONS.md",
                        f"{decision.id} points at {decision.superseded_by}, "
                        f"which is itself superseded by {target.superseded_by}",
                    )
                )
        if decision.active and decision.topic:
            topics.setdefault(decision.topic, []).append(decision.id)
        if decision.active:
            key = " ".join(decision.text.lower().split())
            if key in texts:
                findings.append(
                    Finding(
                        "warning",
                        "duplicate-decision",
                        "DECISIONS.md",
                        f"{decision.id} repeats {texts[key]}",
                    )
                )
            else:
                texts[key] = decision.id
    for topic, ids in sorted(topics.items()):
        if len(ids) > 1:
            findings.append(
                Finding(
                    "error",
                    "topic-conflict",
                    "DECISIONS.md",
                    f"active decisions {', '.join(ids)} share topic {topic}",
                )
            )


def _project(vault: Path, name: str, by_id: dict[str, Decision], findings: list[Finding]) -> None:
    folder = project_dir(vault, name)
    index_rel = f"projects/{name}/INDEX.md"
    index = folder / "INDEX.md"
    if not index.is_file():
        findings.append(Finding("error", "missing-file", index_rel, "INDEX.md is missing"))
    else:
        text = read_text(index)
        if not text.strip():
            findings.append(Finding("error", "empty-file", index_rel, "INDEX.md is empty"))
        else:
            _scan_agent_file(index_rel, text, by_id, findings)
    for filename in ("STATUS.md", "LESSONS.md"):
        path = folder / filename
        relative = f"projects/{name}/{filename}"
        if not path.is_file():
            continue
        text = read_text(path)
        if not text.strip():
            continue
        if filename == "STATUS.md" and line_count(text) > STATUS_MAX_LINES:
            findings.append(
                Finding(
                    "warning",
                    "status-long",
                    relative,
                    f"{line_count(text)} lines (limit {STATUS_MAX_LINES})",
                )
            )
        _scan_agent_file(relative, text, by_id, findings)
    handoffs = folder / "handoffs"
    if not handoffs.is_dir():
        findings.append(
            Finding(
                "error",
                "missing-file",
                f"projects/{name}/handoffs",
                "handoffs/ is missing",
            )
        )
        return
    for path in list_handoffs(folder):
        text = read_text(path)
        relative = rel(vault, path)
        _scan_agent_file(relative, text, by_id, findings)
        if PROGRESS_PING.search(text):
            findings.append(
                Finding(
                    "warning",
                    "progress-ping",
                    relative,
                    "asks for progress; read STATUS.md instead of messaging another agent",
                )
            )
        if _self_handoff(path.name):
            findings.append(
                Finding("warning", "self-handoff", relative, "handoff is addressed to its author")
            )


def _self_handoff(filename: str) -> bool:
    stem = filename.removesuffix(".md")
    match = re.match(r"^\d{4}-\d{2}-\d{2}(?:T\d{4})?-(.+)-to-(.+)$", stem)
    if match is None:
        return False
    target = re.sub(r"-\d+$", "", match.group(2))
    return match.group(1) == target


def _scan_agent_file(
    relative: str, text: str, by_id: dict[str, Decision], findings: list[Finding]
) -> None:
    laundry = APPROVAL_LAUNDRY.search(text)
    if laundry:
        findings.append(
            Finding(
                "error",
                "fake-approval",
                relative,
                f"contains {laundry.group(0)!r}; only DECISIONS.md can record approval",
            )
        )
    cited = set(DECISION_CITE.findall(text))
    for decision_id in sorted(cited):
        decision = by_id.get(decision_id)
        if decision is None:
            findings.append(
                Finding(
                    "warning",
                    "unknown-decision",
                    relative,
                    f"cites {decision_id}, which is not in DECISIONS.md",
                )
            )
            continue
        if decision.active:
            continue
        replacement = decision.superseded_by
        if replacement and replacement not in cited:
            findings.append(
                Finding(
                    "error",
                    "superseded-citation",
                    relative,
                    f"cites superseded {decision_id} without {replacement}",
                )
            )


def render(findings: list[Finding], *, on: date, projects: int, strict: bool) -> tuple[str, int]:
    errors = sum(1 for item in findings if item.severity == "error")
    warnings = sum(1 for item in findings if item.severity == "warning")
    lines = [f"lint as-of={on.isoformat()} projects={projects}"]
    if not findings:
        lines.append("clean")
    else:
        lines.extend(item.format() for item in findings)
        lines.append(
            f"{errors} {_plural(errors, 'error')}, {warnings} {_plural(warnings, 'warning')}"
        )
    code = 1 if errors or (strict and warnings) else 0
    return "\n".join(lines) + "\n", code


def _plural(count: int, word: str) -> str:
    return word if count == 1 else word + "s"
