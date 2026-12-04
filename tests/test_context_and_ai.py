from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from fleet_brain.ai import (
    IntentBrief,
    LessonBullet,
    VaultAnswer,
    ask,
    ask_packet,
    audit_packet,
    condense,
    one_question,
    render_lessons,
    write_brief,
)
from fleet_brain.context import build, render
from fleet_brain.errors import GrokError, MissingAPIKey
from fleet_brain.records import add_lesson, write_handoff
from fleet_brain.vault import read_text, write_text


class _Message:
    def __init__(self, parsed: object) -> None:
        self.parsed = parsed
        self.refusal = None


class _Completion:
    def __init__(self, parsed: object) -> None:
        self.choices = [type("Choice", (), {"message": _Message(parsed)})()]


class FakeCompletions:
    def __init__(self, responder) -> None:
        self.calls: list[dict] = []
        self.responder = responder

    def parse(self, **kwargs: object) -> _Completion:
        self.calls.append(kwargs)
        return _Completion(self.responder(kwargs))


class FakeClient:
    def __init__(self, responder) -> None:
        self.completions = FakeCompletions(responder)
        self.chat = type("Chat", (), {"completions": self.completions})()


def test_context_is_three_files_and_skips_lessons(vault: Path) -> None:
    _path, _notice = add_lesson(vault, "example", "SENTINEL_LESSON_SHOULD_NOT_APPEAR", "quill")
    packet = build(vault, "example", as_of=__import__("datetime").date(2026, 12, 4))
    rendered = render(packet)
    labels = [item.label for item in packet.files]
    assert labels == [
        "DECISIONS.md",
        "projects/example/INDEX.md",
        "projects/example/STATUS.md",
    ]
    assert "SENTINEL_LESSON_SHOULD_NOT_APPEAR" not in rendered
    assert "tokens≈" in rendered
    assert "estimate=chars/4" in rendered
    assert packet.tokens == sum(item.tokens for item in packet.files)


def test_one_question_keeps_the_first() -> None:
    assert one_question("What day? Which theme?") == "What day?"
    assert one_question("   ") == ""
    assert one_question("No question here") == "No question here"


def test_brief_and_ask_use_structured_output_and_drop_outside_citations(vault: Path) -> None:
    def respond(kwargs: dict) -> object:
        model = kwargs["response_format"]
        if model is IntentBrief:
            return IntentBrief(
                task="Publish the Tuesday note",
                deeper_intent="Ship the note without breaking the publish gate.",
                context="D-004 forbids publishing.",
                constraints=["Do not publish"],
                done_when="A handoff exists and STATUS is current.",
                output="A status note.",
                out_of_scope=["Editing DECISIONS.md"],
                clarifying_question="Which Tuesday? And which project?",
            )
        if model is VaultAnswer:
            return VaultAnswer(
                answer="Publishing is not allowed yet.",
                citations=["DECISIONS.md", "LESSONS.md"],
                missing="",
            )
        raise AssertionError(model)

    client = FakeClient(respond)
    brief = write_brief("ship it", vault=vault, project="example", client=client)
    assert "Which Tuesday?" in brief
    assert "And which project?" not in brief
    assert client.completions.calls[0]["model"] == "grok-4.7"
    assert client.completions.calls[0]["reasoning_effort"] == "low"

    answer = ask(vault, "example", "Can we publish?", client=client)
    assert "Publishing is not allowed yet." in answer
    assert "- DECISIONS.md" in answer
    assert "LESSONS.md" in answer
    assert "outside the minimal context" in answer


def test_ask_packet_excludes_lessons(vault: Path) -> None:
    add_lesson(vault, "example", "SENTINEL_LESSON_SHOULD_NOT_APPEAR", "quill")
    packet, allowed = ask_packet(vault, "example")
    assert "SENTINEL_LESSON_SHOULD_NOT_APPEAR" not in packet
    assert "DECISIONS.md" in allowed
    assert "LESSONS.md" not in allowed


def test_audit_packet_keeps_three_handoffs(vault: Path) -> None:
    for hour in range(5):
        write_handoff(
            vault,
            "example",
            "quill",
            "beacon",
            f"Note {hour}.",
            at=datetime(2026, 12, 4, hour, 0, tzinfo=timezone.utc),
        )
    packet, _allowed = audit_packet(vault, on=__import__("datetime").date(2026, 12, 4))
    assert "SENTINEL" not in packet
    assert packet.count("type: handoff") == 3
    assert "T0000" not in packet
    assert "T0100" not in packet
    assert "T0400" in packet


def test_condense_skips_grok_under_the_limit(vault: Path) -> None:
    client = FakeClient(lambda _kwargs: LessonBullet(bullets=["unused"]))
    report = condense(vault, "example", client=client)
    assert "Grok was not called" in report
    assert client.completions.calls == []


def test_condense_archives_then_rewrites(vault: Path) -> None:
    path = vault / "projects" / "example" / "LESSONS.md"
    original = "# Lessons · example\n\n" + "\n".join(
        f"- 2026-12-04 · quill · Lesson number {i} about repeated work." for i in range(45)
    )
    write_text(path, original + "\n")
    client = FakeClient(
        lambda _kwargs: LessonBullet(bullets=["Keep the short lesson.", "Read STATUS first."])
    )
    report = condense(vault, "example", client=client)
    assert "lines " in report
    archived = list((vault / "projects" / "example" / "lessons-archive").glob("LESSONS-*.md"))
    assert len(archived) == 1
    assert "Lesson number 44" in read_text(archived[0])
    rewritten = read_text(path)
    assert "Keep the short lesson." in rewritten
    assert len(rewritten.splitlines()) <= 40
    assert client.completions.calls[0]["response_format"] is LessonBullet


def test_condense_leaves_the_file_when_grok_returns_nothing(vault: Path) -> None:
    path = vault / "projects" / "example" / "LESSONS.md"
    original = "# Lessons\n\n" + "\n".join(f"- line {i}" for i in range(45)) + "\n"
    write_text(path, original)
    client = FakeClient(lambda _kwargs: LessonBullet(bullets=[]))
    with pytest.raises(GrokError, match="no lessons"):
        condense(vault, "example", client=client)
    assert read_text(path) == original
    assert list((vault / "projects" / "example" / "lessons-archive").glob("LESSONS-*.md")) == []


def test_render_lessons_trims_to_the_limit() -> None:
    rendered = render_lessons("example", [f"lesson {i}" for i in range(80)], "LESSONS-x.md")
    assert len(rendered.splitlines()) <= 40
    assert "lesson 0" in rendered


def test_missing_api_key(vault: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    path = vault / "projects" / "example" / "LESSONS.md"
    write_text(path, "\n".join(f"- line {i}" for i in range(45)) + "\n")
    with pytest.raises(MissingAPIKey, match="XAI_API_KEY"):
        condense(vault, "example")


def test_api_errors_redact_the_key(vault: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XAI_API_KEY", "secret-key-value")

    class Boom:
        def parse(self, **_kwargs: object) -> None:
            raise RuntimeError("request failed for secret-key-value")

    client = type(
        "Client",
        (),
        {"chat": type("Chat", (), {"completions": Boom()})()},
    )()
    with pytest.raises(GrokError, match=r"\*\*\*") as caught:
        write_brief("ship it", client=client)
    assert "secret-key-value" not in str(caught.value)
