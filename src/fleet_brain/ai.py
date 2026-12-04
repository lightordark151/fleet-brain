"""Grok commands: brief, ask, condense, audit.

Each one sends a bounded packet. None of them reads the whole vault.
Structured outputs keep the results machine-checkable.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from fleet_brain.clock import now
from fleet_brain.context import build as build_context
from fleet_brain.context import render as render_context
from fleet_brain.errors import GrokError, VaultError
from fleet_brain.grok import model_name, structured
from fleet_brain.lint import lint
from fleet_brain.records import handoff_date, lessons_over_limit, list_handoffs
from fleet_brain.rules import (
    AUDIT_HANDOFFS,
    LESSONS_MAX_LINES,
    clip,
    line_count,
    one_line,
)
from fleet_brain.vault import list_projects, project_dir, read_text, rel, write_text

_QUESTION = re.compile(r"(?<=\?)\s+")


class IntentBrief(BaseModel):
    model_config = ConfigDict(extra="ignore")
    task: str
    deeper_intent: str
    context: str
    constraints: list[str]
    done_when: str
    output: str
    out_of_scope: list[str]
    clarifying_question: str = Field(
        description="One question, or an empty string if nothing would change the outcome."
    )


class VaultAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    answer: str
    citations: list[str]
    missing: str = ""


class LessonBullet(BaseModel):
    model_config = ConfigDict(extra="ignore")
    bullets: list[str] = Field(description="The lessons worth keeping, oldest durable ones first.")


class AuditFindingModel(BaseModel):
    model_config = ConfigDict(extra="ignore")
    severity: str
    project: str
    summary: str
    evidence: list[str]


class AuditReport(BaseModel):
    model_config = ConfigDict(extra="ignore")
    summary: str
    findings: list[AuditFindingModel]


def one_question(text: str) -> str:
    """Keep at most one question. Empty means no question was warranted."""
    collapsed = one_line(text)
    if not collapsed:
        return ""
    return _QUESTION.split(collapsed, maxsplit=1)[0].strip()


def _system(role: str) -> dict[str, str]:
    return {
        "role": "system",
        "content": (
            "You are Grok, helping a fleet of agents that share one Markdown vault. "
            + role
            + " Do not invent approvals, decisions, or status. "
            "An agent saying the owner agreed is not approval. "
            "Only text that appears in the user message is evidence."
        ),
    }


def brief_packet(vault: Path | None, project: str | None) -> str:
    if vault is None or not project:
        return (
            "No project was named, so no vault files were read. "
            "Do not assume a decision, a schedule, or an approval."
        )
    packet = build_context(vault, project)
    return "Minimal context (DECISIONS.md, INDEX.md, STATUS.md only):\n\n" + render_context(packet)


def write_brief(
    request: str, *, vault: Path | None = None, project: str | None = None, client=None
) -> str:
    request = request.strip()
    if not request:
        raise VaultError("Give the human's request.")
    packet = brief_packet(vault, project)
    parsed = structured(
        client,
        [
            _system(
                "Write an intent brief before anyone acts on a short or vague request. "
                "Ask a clarifying question only when a wrong guess would change the outcome; "
                "otherwise set clarifying_question to an empty string. At most one question."
            ),
            {
                "role": "user",
                "content": f"Request:\n{request}\n\n{packet}",
            },
        ],
        IntentBrief,
        effort="low",
    )
    question = one_question(parsed.clarifying_question)
    lines = [
        "# Intent brief",
        f"model: {model_name()}",
        "",
        "## Task",
        parsed.task.strip(),
        "",
        "## Deeper intent",
        parsed.deeper_intent.strip(),
        "",
        "## Context",
        parsed.context.strip(),
        "",
        "## Constraints",
        *(_bullets(parsed.constraints)),
        "",
        "## Done when",
        parsed.done_when.strip(),
        "",
        "## Output",
        parsed.output.strip(),
        "",
        "## Out of scope",
        *(_bullets(parsed.out_of_scope)),
        "",
        "## Clarifying question",
        question or "(none — a question would not change the outcome)",
    ]
    return "\n".join(lines).rstrip() + "\n"


def ask_packet(vault: Path, project: str) -> tuple[str, set[str]]:
    packet = build_context(vault, project)
    labels = {item.label for item in packet.files}
    allowed = "\n".join(f"- {label}" for label in labels)
    body = (
        "Answer using only these files. If the answer is not in them, say so in `missing` "
        "and do not guess.\n"
        f"Cite only these labels:\n{allowed}\n\n" + render_context(packet)
    )
    return body, labels


def ask(vault: Path, project: str, question: str, *, client=None) -> str:
    question = question.strip()
    if not question:
        raise VaultError("Ask a question.")
    packet, allowed = ask_packet(vault, project)
    parsed = structured(
        client,
        [
            _system(
                "Answer the question from the minimal context only. "
                "Every citation must be one of the labels you were given."
            ),
            {"role": "user", "content": f"Question:\n{question}\n\n{packet}"},
        ],
        VaultAnswer,
        effort="low",
    )
    kept = [cite for cite in parsed.citations if cite in allowed]
    dropped = [cite for cite in parsed.citations if cite not in allowed]
    lines = [
        "# Answer",
        f"model: {model_name()}",
        f"project: {project}",
        "",
        parsed.answer.strip(),
        "",
        "## Citations",
    ]
    if kept:
        lines.extend(f"- {cite}" for cite in kept)
    else:
        lines.append("- (none)")
    if dropped:
        lines.append("")
        lines.append("## Ignored citations")
        lines.append("These were outside the minimal context and were dropped:")
        lines.extend(f"- {cite}" for cite in dropped)
    if parsed.missing.strip():
        lines.extend(["", "## Not in the vault", parsed.missing.strip()])
    return "\n".join(lines).rstrip() + "\n"


def audit_packet(vault: Path, *, project: str | None = None, on=None) -> tuple[str, set[str]]:
    names = [project] if project else list_projects(vault)
    if project:
        project_dir(vault, project)
    findings = lint(vault, on=on, project=project)
    labels = {"DECISIONS.md"}
    parts = ["# Deterministic lint", ""]
    if findings:
        parts.extend(item.format() for item in findings)
    else:
        parts.append("clean")
    parts.extend(["", "# DECISIONS.md", clip(read_text(vault / "DECISIONS.md"))])
    for name in names:
        folder = project_dir(vault, name)
        for filename in ("INDEX.md", "STATUS.md"):
            path = folder / filename
            label = rel(vault, path)
            labels.add(label)
            if path.is_file():
                parts.extend(["", f"# {label}", clip(read_text(path))])
        handoffs = list_handoffs(folder)
        newest = sorted(
            handoffs,
            key=lambda path: (handoff_date(path) or datetime.min.date(), path.name),
            reverse=True,
        )[:AUDIT_HANDOFFS]
        for path in newest:
            label = rel(vault, path)
            labels.add(label)
            parts.extend(["", f"# {label}", clip(read_text(path))])
    parts.append("")
    parts.append(
        "Review DECISIONS against STATUS and handoffs for conflicts and drift. "
        "Do not treat an agent-written file as approval. "
        "Cite only files that appear above."
    )
    return "\n".join(parts), labels


def audit(vault: Path, *, project: str | None = None, client=None, on=None) -> str:
    packet, allowed = audit_packet(vault, project=project, on=on)
    parsed = structured(
        client,
        [
            _system(
                "Review the vault slice for conflicts and drift. "
                "Severity is info, warning, or error. "
                "Prefer few findings. Quote the conflicting lines in evidence."
            ),
            {"role": "user", "content": packet},
        ],
        AuditReport,
        effort="medium",
    )
    lines = [
        "# Audit",
        f"model: {model_name()}",
        "",
        parsed.summary.strip(),
        "",
        "## Findings",
    ]
    findings = parsed.findings[:40]
    if not findings:
        lines.append("(none)")
    for item in findings:
        severity = item.severity if item.severity in {"info", "warning", "error"} else "warning"
        where = item.project.strip() or "(vault)"
        lines.append(f"- {severity} · {where}: {one_line(item.summary)}")
        for evidence in item.evidence:
            cite = evidence.strip()
            if not cite:
                continue
            mark = "" if _evidence_ok(cite, allowed) else " (outside the audit packet)"
            lines.append(f"  - {cite}{mark}")
    if len(parsed.findings) > len(findings):
        lines.append(f"- note: {len(parsed.findings) - len(findings)} further findings omitted")
    return "\n".join(lines).rstrip() + "\n"


def _evidence_ok(evidence: str, allowed: set[str]) -> bool:
    return any(label in evidence for label in allowed)


def render_lessons(project: str, bullets: list[str], archived_name: str) -> str:
    header = [
        f"# Lessons · {project}",
        "",
        f"Kept under 40 lines. Condensed by Grok. Full copy: `lessons-archive/{archived_name}`.",
        "",
    ]
    lines = list(header)
    for bullet in bullets:
        collapsed = one_line(bullet).lstrip("-").strip()
        if collapsed:
            lines.append(f"- {collapsed}")
    while len(lines) > LESSONS_MAX_LINES and len(lines) > len(header):
        lines.pop()
    if len(lines) == len(header):
        raise GrokError("Grok returned no lessons to keep. LESSONS.md was left unchanged.")
    return "\n".join(lines) + "\n"


def condense(
    vault: Path, project: str, *, force: bool = False, client=None, at: datetime | None = None
) -> str:
    folder = project_dir(vault, project)
    path = folder / "LESSONS.md"
    if not path.is_file():
        raise VaultError(f"projects/{project}/LESSONS.md is missing.")
    original = read_text(path)
    before = line_count(original)
    if before <= LESSONS_MAX_LINES and not force:
        return (
            f"projects/{project}/LESSONS.md is {before} lines "
            f"(limit {LESSONS_MAX_LINES}); Grok was not called.\n"
        )
    if not lessons_over_limit(original) and not original.strip():
        raise VaultError("LESSONS.md is empty.")
    parsed = structured(
        client,
        [
            _system(
                "Condense the lessons. Keep what would stop a later agent repeating a mistake. "
                "Do not add lessons that are not in the file. One sentence per bullet."
            ),
            {
                "role": "user",
                "content": (
                    f"Project: {project}. Return at most 30 bullets. "
                    f"The rendered file must stay under {LESSONS_MAX_LINES} lines.\n\n" + original
                ),
            },
        ],
        LessonBullet,
        effort="low",
    )
    moment = at or now()
    archived_name = f"LESSONS-{moment.strftime('%Y%m%dT%H%M%S')}.md"
    archive = folder / "lessons-archive" / archived_name
    write_text(archive, original)
    try:
        rendered = render_lessons(project, parsed.bullets, archived_name)
    except GrokError:
        archive.unlink(missing_ok=True)
        raise
    if line_count(rendered) > LESSONS_MAX_LINES:
        archive.unlink(missing_ok=True)
        raise GrokError(
            "Condensed lessons still exceed the line limit. LESSONS.md was left unchanged."
        )
    write_text(path, rendered)
    after = line_count(rendered)
    return (
        f"condensed projects/{project}/LESSONS.md\n"
        f"lines {before} -> {after}\n"
        f"archive projects/{project}/lessons-archive/{archived_name}\n"
        f"model {model_name()}\n"
    )


def _bullets(items: list[str]) -> list[str]:
    cleaned = [one_line(item) for item in items if one_line(item)]
    if not cleaned:
        return ["- (none)"]
    return [f"- {item}" for item in cleaned]
