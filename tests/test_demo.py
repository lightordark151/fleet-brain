from __future__ import annotations

import json
import shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from fleet_brain.demo import TURNS, TurnSession, run_day, tool_specs
from fleet_brain.vault import read_text


class _Function:
    def __init__(self, name: str, arguments: str) -> None:
        self.name = name
        self.arguments = arguments


class _ToolCall:
    def __init__(self, call_id: str, name: str, arguments: dict) -> None:
        self.id = call_id
        self.function = _Function(name, json.dumps(arguments))


class _Message:
    def __init__(self, content: str | None = None, tool_calls: list | None = None) -> None:
        self.content = content
        self.tool_calls = tool_calls

    def model_dump(self, exclude_none: bool = False) -> dict:
        data: dict = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            data["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in self.tool_calls
            ]
        return data


class _Completions:
    def __init__(self, messages: list[_Message]) -> None:
        self.messages = list(messages)
        self.calls: list[dict] = []

    def create(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        message = self.messages.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_offline_day_updates_status_and_leaves_decisions(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    shutil.copytree(Path("examples/vault"), vault)
    before = (vault / "DECISIONS.md").read_bytes()
    transcript = run_day(vault, offline=True)
    assert "offline rehearsal" in transcript
    assert "decisions: unchanged" in transcript
    assert before == (vault / "DECISIONS.md").read_bytes()
    status = read_text(vault / "projects" / "pebble-docs" / "STATUS.md")
    assert "Links on the Tuesday draft check out." in status
    assert "Tuesday draft is ready for a link check." in transcript
    assert "saved a full draft cycle" in read_text(
        vault / "projects" / "pebble-docs" / "LESSONS.md"
    )
    handoffs = list((vault / "projects" / "kite-status" / "handoffs").glob("*.md"))
    assert any("ledger-to-quill" in path.name for path in handoffs)
    names = [spec["function"]["name"] for spec in tool_specs()]
    assert "record_decision" not in names
    assert names[0] == "read_context"


def test_writes_are_refused_until_context_is_read(vault: Path) -> None:
    turn = replace(TURNS[0], project="example")
    session = TurnSession(vault, turn)
    refused = session.call(
        "update_status",
        {"project": "example", "text": "- State: too soon.", "agent": "quill"},
    )
    assert refused.startswith("refused:")
    assert "update_status" not in session.did
    assert session.call("read_context", {"project": "example"}).startswith("context ")
    wrong_agent = session.call(
        "update_status",
        {"project": "example", "text": "- State: wrong agent.", "agent": "beacon"},
    )
    assert "belongs to quill" in wrong_agent
    updated = session.call(
        "update_status",
        {
            "project": "example",
            "text": "- State: draft is ready.\n- Next: beacon.",
            "agent": "quill",
        },
    )
    assert updated.startswith("updated")


def test_runner_writes_status_when_grok_does_not(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    shutil.copytree(Path("examples/vault"), vault)
    completions = _Completions([_Message(content="I read nothing and I am finished.")] * 3)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    transcript = run_day(vault, offline=False, client=client)
    assert "Grok tool loop" in transcript
    assert "runner: no status update" in transcript
    assert "runner: no handoff" in transcript
    assert "decisions: unchanged" in transcript
    assert completions.calls[0]["model"] == "grok-4.7"
    assert completions.calls[0]["reasoning_effort"] == "low"
    tool_names = [item["function"]["name"] for item in completions.calls[0]["tools"]]
    assert "read_context" in tool_names
    status = read_text(vault / "projects" / "pebble-docs" / "STATUS.md")
    assert "Links on the Tuesday draft check out." in status
    assert "Tuesday draft is ready for a link check." in transcript
