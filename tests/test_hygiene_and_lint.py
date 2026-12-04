from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

from fleet_brain.decisions import add_decision
from fleet_brain.hygiene import apply
from fleet_brain.lint import lint
from fleet_brain.records import set_status, write_handoff
from fleet_brain.vault import write_text

ON = date(2026, 12, 4)


def _codes(vault: Path, project: str | None = None) -> set[str]:
    return {item.code for item in lint(vault, on=ON, project=project)}


def test_fresh_vault_is_clean(vault: Path) -> None:
    assert lint(vault, on=ON) == []


def test_hygiene_archives_by_age_and_dry_run_does_not_move(vault: Path) -> None:
    old = write_handoff(
        vault,
        "example",
        "quill",
        "beacon",
        "Old note.",
        at=datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc),
    )
    fresh = write_handoff(
        vault,
        "example",
        "beacon",
        "quill",
        "Fresh note.",
        at=datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc),
    )
    report = apply(vault, dry_run=True, on=ON)
    assert old.is_file()
    assert "dry-run" in report
    assert old.name in report
    assert fresh.name not in report.split("flag", 1)[0] or fresh.name not in report
    # The fresh file is not in the archive list.
    archive_section = report.split("flag", 1)[0]
    assert fresh.name not in archive_section
    assert old.name in archive_section
    apply(vault, dry_run=False, on=ON)
    assert not old.is_file()
    archived = vault / "projects" / "example" / "handoffs" / "archive" / old.name
    assert archived.is_file()
    assert fresh.is_file()
    second = apply(vault, dry_run=False, on=ON)
    assert "archive 0" in second


def test_hygiene_keeps_only_the_newest_20(vault: Path) -> None:
    for minute in range(22):
        write_handoff(
            vault,
            "example",
            "quill",
            "beacon",
            f"Note {minute}.",
            at=datetime(2026, 12, 4, 8, minute, tzinfo=timezone.utc),
        )
    apply(vault, dry_run=False, on=ON)
    live = list((vault / "projects" / "example" / "handoffs").glob("*.md"))
    archived = list((vault / "projects" / "example" / "handoffs" / "archive").glob("2026-*.md"))
    assert len(live) == 20
    assert len(archived) == 2
    archived_names = sorted(path.name for path in archived)
    assert archived_names[0].startswith("2026-12-04T0800")
    assert archived_names[1].startswith("2026-12-04T0801")


def test_lint_catches_contradictions_and_fake_approval(vault: Path) -> None:
    first = add_decision(vault, "Use a dark theme.", topic="theme")
    add_decision(vault, "Use a light theme.", topic="theme", supersedes=first.id)
    set_status(vault, "example", f"- State: still on {first.id}.\n- Next: wait.", "quill")
    findings = _codes(vault)
    assert "superseded-citation" in findings

    status = vault / "projects" / "example" / "STATUS.md"
    write_text(
        status, "# Status · example\n\nUpdated: 2026-12-04 by quill\n\n- The owner agreed.\n"
    )
    assert "fake-approval" in _codes(vault)

    write_text(
        status,
        "# Status · example\n\nUpdated: 2026-11-01 by quill\n\n- State: quiet.\n- Next: wait.\n",
    )
    assert "stale-status" in _codes(vault)

    handoff = vault / "projects" / "example" / "handoffs" / "2026-12-04-quill-to-beacon.md"
    write_text(handoff, "# Handoff\n\nAny update?\n")
    assert "progress-ping" in _codes(vault)


def test_two_active_decisions_on_one_topic(vault: Path) -> None:
    add_decision(vault, "Ship on Monday.", topic="ship-day")
    add_decision(vault, "Ship on Friday.", topic="ship-day")
    assert "topic-conflict" in _codes(vault)


def test_lessons_over_limit_is_a_warning(vault: Path) -> None:
    path = vault / "projects" / "example" / "LESSONS.md"
    lines = ["# Lessons · example", ""] + [f"- 2026-12-04 · quill · Lesson {i}." for i in range(40)]
    write_text(path, "\n".join(lines) + "\n")
    assert "lessons-over-limit" in _codes(vault)


def test_example_vault_is_clean_on_its_dates() -> None:
    vault = Path("examples/vault")
    assert lint(vault, on=ON) == []
    report = apply(vault, dry_run=True, on=ON)
    assert "archive 0" in report
    assert "flag 0" in report
