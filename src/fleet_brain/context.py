"""The only context an agent should read before doing work."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fleet_brain.records import parse_updated
from fleet_brain.rules import STATUS_STALE_DAYS, estimate_tokens
from fleet_brain.vault import project_dir, rel, require_file


@dataclass(frozen=True)
class ContextFile:
    label: str
    text: str

    @property
    def characters(self) -> int:
        return len(self.text)

    @property
    def tokens(self) -> int:
        return estimate_tokens(self.text)


@dataclass(frozen=True)
class ContextPacket:
    project: str
    files: list[ContextFile]
    note: str

    @property
    def characters(self) -> int:
        return sum(item.characters for item in self.files)

    @property
    def tokens(self) -> int:
        return sum(item.tokens for item in self.files)


def build(vault: Path, project: str, *, as_of=None) -> ContextPacket:
    """DECISIONS.md + INDEX.md + STATUS.md. Never the rest of the vault."""
    from fleet_brain.clock import today

    folder = project_dir(vault, project)
    files = [
        ContextFile("DECISIONS.md", require_file(vault / "DECISIONS.md", "DECISIONS.md")),
        ContextFile(
            rel(vault, folder / "INDEX.md"),
            require_file(folder / "INDEX.md", f"projects/{project}/INDEX.md"),
        ),
        ContextFile(
            rel(vault, folder / "STATUS.md"),
            require_file(folder / "STATUS.md", f"projects/{project}/STATUS.md"),
        ),
    ]
    note = ""
    updated = parse_updated(files[2].text)
    on = as_of or today()
    if updated is None:
        note = "note: STATUS.md has no Updated date"
    else:
        age = (on - updated).days
        if age >= STATUS_STALE_DAYS:
            note = (
                f"note: STATUS.md is stale (updated {updated.isoformat()}, "
                f"as-of {on.isoformat()}, window {STATUS_STALE_DAYS} days)"
            )
    return ContextPacket(project=project, files=files, note=note)


def render(packet: ContextPacket) -> str:
    lines = [
        (
            f"context project={packet.project} files={len(packet.files)} "
            f"chars={packet.characters} tokens≈{packet.tokens} estimate=chars/4"
        )
    ]
    if packet.note:
        lines.append(packet.note)
    lines.append("read only these files before work")
    for item in packet.files:
        lines.append(f"--- {item.label} ({item.characters} chars, tokens≈{item.tokens})")
        lines.append(item.text.rstrip("\n"))
    return "\n".join(lines) + "\n"
