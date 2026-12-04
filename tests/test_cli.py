from __future__ import annotations

from pathlib import Path

import pytest

from fleet_brain.cli import main
from fleet_brain.vault import read_text


def test_help() -> None:
    with pytest.raises(SystemExit) as caught:
        main(["--help"])
    assert caught.value.code == 0


def test_init_context_status_and_lint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    vault = tmp_path / "vault"
    assert main(["init", str(vault)]) == 0
    assert main(["context", "example", "--vault", str(vault)]) == 0
    out = capsys.readouterr().out
    assert "projects/example/STATUS.md" in out
    assert "tokens≈" in out
    assert (
        main(
            [
                "status",
                "example",
                "--set",
                "- State: the draft is ready.\n- Next: check links.",
                "--agent",
                "quill",
                "--vault",
                str(vault),
            ]
        )
        == 0
    )
    assert "by quill" in read_text(vault / "projects" / "example" / "STATUS.md")
    assert main(["lint", "--vault", str(vault)]) == 0
    assert "clean" in capsys.readouterr().out


def test_decide_requires_attestation(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    vault = tmp_path / "vault"
    main(["init", str(vault)])
    capsys.readouterr()
    code = main(["decide", "--text", "Ship on Tuesday.", "--vault", str(vault)])
    assert code == 2
    assert "human-approved" in capsys.readouterr().err
    assert (
        main(
            [
                "decide",
                "--text",
                "Ship on Tuesday.",
                "--topic",
                "ship-day",
                "--human-approved",
                "--vault",
                str(vault),
            ]
        )
        == 0
    )
    assert "D-001" in capsys.readouterr().out
    assert (
        main(
            [
                "decide",
                "--text",
                "Ship on Wednesday.",
                "--supersedes",
                "D-001",
                "--human-approved",
                "--vault",
                str(vault),
            ]
        )
        == 0
    )
    text = read_text(vault / "DECISIONS.md")
    assert "Ship on Tuesday." in text
    assert "superseded by D-002" in text


def test_handoff_lesson_hygiene_and_new(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    vault = tmp_path / "vault"
    main(["init", str(vault)])
    assert main(["new", "pebble-docs", "--summary", "Fictional docs.", "--vault", str(vault)]) == 0
    assert (
        main(
            [
                "handoff",
                "pebble-docs",
                "--from",
                "quill",
                "--to",
                "beacon",
                "--note",
                "Draft is ready.",
                "--vault",
                str(vault),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "lesson",
                "pebble-docs",
                "--text",
                "Read status before drafting.",
                "--agent",
                "quill",
                "--vault",
                str(vault),
            ]
        )
        == 0
    )
    assert main(["hygiene", "--dry-run", "--vault", str(vault), "--as-of", "2026-12-04"]) == 0
    report = capsys.readouterr().out
    assert "dry-run" in report
    assert main(["context", "../etc", "--vault", str(vault)]) == 1
    assert "Project names" in capsys.readouterr().err


def test_grok_commands_without_a_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch
) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    vault = tmp_path / "vault"
    main(["init", str(vault)])
    capsys.readouterr()
    assert main(["brief", "ship the note"]) == 2
    assert "XAI_API_KEY" in capsys.readouterr().err
    assert main(["ask", "Can we publish?", "--project", "example", "--vault", str(vault)]) == 2
    assert "XAI_API_KEY" in capsys.readouterr().err
    assert main(["condense", "example", "--vault", str(vault)]) == 0
    assert "Grok was not called" in capsys.readouterr().out
