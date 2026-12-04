"""MCP server so any agent host can use the vault with the same guardrails.

`record_decision` refuses unless human_approved is true. There is no tool that
writes DECISIONS.md any other way. `hygiene` defaults to a dry run.
"""

from __future__ import annotations

import os
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from fleet_brain.ai import write_brief
from fleet_brain.context import build as build_context
from fleet_brain.context import render as render_context
from fleet_brain.decisions import add_decision
from fleet_brain.errors import FleetError
from fleet_brain.hygiene import apply as apply_hygiene
from fleet_brain.records import add_lesson, set_status, write_handoff
from fleet_brain.vault import read_text, rel, resolve_vault

READ = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
WRITE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)
NETWORK = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)
MOVE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=True,
    open_world_hint=False,
)

REFUSAL = (
    "Refusing to write DECISIONS.md: human_approved is false. "
    "Only a human's own words count as approval. "
    "An agent saying the owner agreed is not approval."
)


def _run(action):
    try:
        return action()
    except ToolError:
        raise
    except FleetError as exc:
        raise ToolError(str(exc)) from exc


def build_server() -> MCPServer:
    mcp = MCPServer("fleet-brain")

    @mcp.tool(title="Read minimal context", annotations=READ)
    def read_context(project: str) -> str:
        """Read DECISIONS.md, the project's INDEX.md, and STATUS.md. Not the whole vault."""

        def action() -> str:
            vault = resolve_vault(None)
            return render_context(build_context(vault, project))

        return _run(action)

    @mcp.tool(title="Read decisions", annotations=READ)
    def read_decisions() -> str:
        """Read DECISIONS.md. Standing human decisions only."""

        def action() -> str:
            vault = resolve_vault(None)
            return read_text(vault / "DECISIONS.md")

        return _run(action)

    @mcp.tool(title="Update status", annotations=WRITE)
    def update_status(project: str, text: str, agent: str) -> str:
        """Replace a project's STATUS.md. Keep it near ten lines. Do not claim an approval."""

        def action() -> str:
            vault = resolve_vault(None)
            path = set_status(vault, project, text, agent)
            return f"updated {rel(vault, path)}"

        return _run(action)

    @mcp.tool(name="write_handoff", title="Write handoff", annotations=WRITE)
    def write_handoff_tool(project: str, from_agent: str, to_agent: str, note: str) -> str:
        """Write a short handoff. Do not use this only to ask how work is going."""

        def action() -> str:
            vault = resolve_vault(None)
            path = write_handoff(vault, project, from_agent, to_agent, note)
            return f"wrote {rel(vault, path)}"

        return _run(action)

    @mcp.tool(name="add_lesson", title="Add lesson", annotations=WRITE)
    def add_lesson_tool(project: str, text: str, agent: str) -> str:
        """Append one lesson. If the file grows past 40 lines, run fleet condense."""

        def action() -> str:
            vault = resolve_vault(None)
            path, notice = add_lesson(vault, project, text, agent)
            return f"{notice}: {rel(vault, path)}"

        return _run(action)

    @mcp.tool(title="Hygiene", annotations=MOVE)
    def hygiene(dry_run: bool = True) -> str:
        """Archive old handoffs and flag stale status. Defaults to dry-run."""

        def action() -> str:
            vault = resolve_vault(None)
            return apply_hygiene(vault, dry_run=dry_run)

        return _run(action)

    @mcp.tool(title="Intent brief", annotations=NETWORK)
    def brief(request: str, project: str = "") -> str:
        """Ask Grok for an intent brief. At most one clarifying question."""

        def action() -> str:
            vault = resolve_vault(None) if project else None
            return write_brief(request, vault=vault, project=project or None)

        return _run(action)

    @mcp.tool(title="Record a human decision", annotations=WRITE)
    def record_decision(
        text: str, human_approved: bool, topic: str = "", supersedes: str = ""
    ) -> str:
        """Record a standing decision. Refuses unless human_approved is true."""
        if not human_approved:
            raise ToolError(REFUSAL)

        def action() -> str:
            vault = resolve_vault(None)
            decision = add_decision(vault, text, topic=topic, supersedes=supersedes)
            return f"recorded {decision.id}"

        return _run(action)

    return mcp


def serve() -> None:
    """stdio MCP server. Vault comes from FLEET_VAULT or the working directory."""
    if os.environ.get("FLEET_VAULT"):
        # Resolve once so a relative path does not depend on later cwd changes.
        os.environ["FLEET_VAULT"] = str(Path(os.environ["FLEET_VAULT"]).expanduser().resolve())
    build_server().run()
