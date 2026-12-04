from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from fleet_brain.decisions import add_decision, parse_decisions
from fleet_brain.errors import GuardrailError, VaultError
from fleet_brain.records import add_lesson, set_status, write_handoff
from fleet_brain.rules import estimate_tokens
from fleet_brain.scaffold import create_project
from fleet_brain.vault import project_dir, read_text


def test_token_estimate() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("abcde") == 2


def test_init_hides_the_sample_heading_inside_a_fence(vault: Path) -> None:
    parsed = parse_decisions(read_text(vault / "DECISIONS.md"))
    assert parsed.decisions == []
    assert parsed.problems == []
    assert (vault / "projects" / "example" / "STATUS.md").is_file()
    assert (vault / "projects" / "example" / "handoffs" / "archive" / "README.md").is_file()


def test_init_refuses_a_non_empty_directory(tmp_path: Path) -> None:
    target = tmp_path / "busy"
    target.mkdir()
    (target / "notes.txt").write_text("keep me\n", encoding="utf-8")
    with pytest.raises(VaultError, match="not empty"):
        from fleet_brain.scaffold import init_vault

        init_vault(target)


def test_project_names_and_symlink_escape(vault: Path, tmp_path: Path) -> None:
    with pytest.raises(VaultError):
        create_project(vault, "Example", "nope")
    with pytest.raises(VaultError):
        project_dir(vault, "../secrets")
    outside = tmp_path / "outside"
    outside.mkdir()
    (vault / "projects" / "evil").symlink_to(outside, target_is_directory=True)
    with pytest.raises(VaultError, match="leave the vault"):
        project_dir(vault, "evil")


def test_decisions_are_appended_and_superseded_not_deleted(vault: Path) -> None:
    first = add_decision(vault, "Publish on Tuesdays only.", topic="publish-day")
    second = add_decision(
        vault,
        "Publish on Wednesdays only.",
        topic="publish-day",
        supersedes=first.id,
    )
    text = read_text(vault / "DECISIONS.md")
    assert "Publish on Tuesdays only." in text
    assert f"## {first.id} · 2026-12-04 · superseded by {second.id} · topic: publish-day" in text
    assert f"## {second.id} · 2026-12-04 · active · topic: publish-day" in text
    parsed = parse_decisions(text)
    by_id = {item.id: item for item in parsed.decisions}
    assert not by_id[first.id].active
    assert by_id[second.id].active
    assert by_id[second.id].topic == "publish-day"


def test_cannot_supersede_twice(vault: Path) -> None:
    first = add_decision(vault, "Use a dark theme.", topic="theme")
    add_decision(vault, "Use a light theme.", supersedes=first.id)
    with pytest.raises(VaultError, match="already superseded"):
        add_decision(vault, "Use no theme.", supersedes=first.id)


def test_status_stays_short_and_refuses_fake_approval(vault: Path) -> None:
    path = set_status(
        vault,
        "example",
        "- State: draft is ready.\n- Next: check links.\n- Decisions in force: none yet.",
        "quill",
    )
    text = read_text(path)
    assert "Updated: 2026-12-04 by quill" in text
    assert len(text.splitlines()) <= 12
    with pytest.raises(GuardrailError, match="not approval"):
        set_status(vault, "example", "- State: the owner agreed to publish.", "quill")
    with pytest.raises(VaultError, match="near 10 lines"):
        set_status(vault, "example", "\n".join(f"- line {i}" for i in range(20)), "quill")


def test_handoff_and_lesson(vault: Path) -> None:
    path = write_handoff(
        vault,
        "example",
        "quill",
        "beacon",
        "Draft is ready for a link check.",
        at=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc),
    )
    assert path.name == "2026-12-04T1200-quill-to-beacon.md"
    again = write_handoff(
        vault,
        "example",
        "quill",
        "beacon",
        "Second note.",
        at=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc),
    )
    assert again.name.endswith("-2.md")
    lesson_path, notice = add_lesson(vault, "example", "Check links before a rewrite.", "beacon")
    assert notice == "lesson recorded"
    assert "Check links before a rewrite." in read_text(lesson_path)
    _path, again_notice = add_lesson(
        vault, "example", "Check links before a rewrite.", "beacon", on=date(2026, 12, 4)
    )
    assert again_notice == "lesson already present"
    with pytest.raises(GuardrailError):
        write_handoff(vault, "example", "quill", "beacon", "The owner agreed, ship it.")
