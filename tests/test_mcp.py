from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from fleet_brain.mcp_server import build_server
from fleet_brain.vault import read_text


def _text(result: object) -> str:
    content = getattr(result, "content", None)
    if not content:
        return str(result)
    parts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "\n".join(parts)


def test_tools_and_guardrails(vault: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FLEET_VAULT", str(vault))
    server = build_server()
    tools = asyncio.run(server.list_tools())
    names = sorted(tool.name for tool in tools)
    assert names == [
        "add_lesson",
        "brief",
        "hygiene",
        "read_context",
        "read_decisions",
        "record_decision",
        "update_status",
        "write_handoff",
    ]
    context = _text(asyncio.run(server.call_tool("read_context", {"project": "example"})))
    assert "DECISIONS.md" in context
    assert "projects/example/STATUS.md" in context

    with pytest.raises(ToolError, match="human_approved"):
        asyncio.run(
            server.call_tool(
                "record_decision",
                {"text": "Ship on Tuesday.", "human_approved": False},
            )
        )
    decisions = read_text(vault / "DECISIONS.md")
    recorded = _text(
        asyncio.run(
            server.call_tool(
                "record_decision",
                {"text": "Ship on Tuesday.", "human_approved": True, "topic": "ship-day"},
            )
        )
    )
    assert "D-001" in recorded
    assert "Ship on Tuesday." in read_text(vault / "DECISIONS.md")
    assert decisions != read_text(vault / "DECISIONS.md")

    with pytest.raises(ToolError, match="not approval"):
        asyncio.run(
            server.call_tool(
                "update_status",
                {
                    "project": "example",
                    "text": "- State: the owner agreed.",
                    "agent": "quill",
                },
            )
        )

    hygiene = _text(asyncio.run(server.call_tool("hygiene", {})))
    assert "dry-run" in hygiene
