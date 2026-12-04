"""A day in a three-agent fleet.

Offline mode replays the protocol with no model call. Online mode lets Grok
drive the same tools. Either way the runner enforces the loop: read the
minimal context, then status, then a handoff. DECISIONS.md is not a tool.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from fleet_brain.context import build as build_context
from fleet_brain.context import render as render_context
from fleet_brain.errors import FleetError
from fleet_brain.grok import model_name, reasoning_effort
from fleet_brain.records import add_lesson, set_status, write_handoff
from fleet_brain.vault import read_text

SYSTEM = (
    "You are one agent in a fleet that shares a Markdown vault. "
    "Call read_context before any write. Then update_status and write_handoff. "
    "Do not invent an approval and do not try to edit decisions. "
    "Keep the status near ten lines. Do not message anyone only to ask progress."
)


@dataclass(frozen=True)
class Turn:
    agent: str
    project: str
    next_agent: str
    status_body: str
    handoff_note: str
    lesson: str | None
    assignment: str

    def script(self) -> list[tuple[str, dict]]:
        calls: list[tuple[str, dict]] = [
            ("read_context", {"project": self.project}),
            (
                "update_status",
                {"project": self.project, "text": self.status_body, "agent": self.agent},
            ),
        ]
        if self.lesson:
            calls.append(
                (
                    "add_lesson",
                    {"project": self.project, "text": self.lesson, "agent": self.agent},
                )
            )
        calls.append(
            (
                "write_handoff",
                {
                    "project": self.project,
                    "from_agent": self.agent,
                    "to_agent": self.next_agent,
                    "note": self.handoff_note,
                },
            )
        )
        return calls


TURNS: tuple[Turn, ...] = (
    Turn(
        agent="quill",
        project="pebble-docs",
        next_agent="beacon",
        status_body=(
            "- State: Tuesday draft is ready for a link check.\n"
            "- Next: beacon checks links. Do not publish.\n"
            "- Decisions in force: D-001, D-003, D-004."
        ),
        handoff_note="Tuesday draft is ready for a link check. Do not publish.",
        lesson=None,
        assignment=(
            "You are quill, the drafting agent for pebble-docs. "
            "Read the minimal context. Set status: the Tuesday draft is ready for a link check, "
            "and do not publish. Handoff that to beacon."
        ),
    ),
    Turn(
        agent="beacon",
        project="pebble-docs",
        next_agent="ledger",
        status_body=(
            "- State: Links on the Tuesday draft check out.\n"
            "- Next: nobody publishes unless a decision says so.\n"
            "- Decisions in force: D-001, D-003, D-004."
        ),
        handoff_note="Links check out. I did not ask for a rewrite. Do not publish.",
        lesson="A link check before a rewrite saved a full draft cycle.",
        assignment=(
            "You are beacon, the checking agent for pebble-docs. "
            "Read the minimal context. The links check out. Update status, "
            "record a lesson about checking links before asking for a rewrite, "
            "and hand off to ledger. Do not publish."
        ),
    ),
    Turn(
        agent="ledger",
        project="kite-status",
        next_agent="quill",
        status_body=(
            "- State: Weekend bulletin note is current.\n"
            "- Next: quill reads this file before drafting. Do not publish.\n"
            "- Decisions in force: D-004."
        ),
        handoff_note="Bulletin note is current. Next agent should read STATUS.md.",
        lesson=None,
        assignment=(
            "You are ledger, on kite-status. Read the minimal context. "
            "The weekend bulletin note is current. Update status and hand off to quill. "
            "Do not publish, and do not ask anyone whether they are finished."
        ),
    ),
)


def tool_specs() -> list[dict]:
    def function(name: str, description: str, properties: dict, required: list[str]) -> dict:
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                    "additionalProperties": False,
                },
            },
        }

    project = {"type": "string", "description": "Project slug, such as pebble-docs."}
    agent = {"type": "string", "description": "Agent name. Use your own name."}
    return [
        function(
            "read_context",
            "Read DECISIONS.md, INDEX.md, and STATUS.md for one project. Call this before writing.",
            {"project": project},
            ["project"],
        ),
        function(
            "read_decisions",
            "Read DECISIONS.md only. This does not replace read_context.",
            {},
            [],
        ),
        function(
            "update_status",
            "Replace STATUS.md. About ten lines. Do not claim an approval.",
            {
                "project": project,
                "text": {"type": "string", "description": "Short status body."},
                "agent": agent,
            },
            ["project", "text", "agent"],
        ),
        function(
            "write_handoff",
            "Leave a short note for the next agent. Not a progress ping.",
            {
                "project": project,
                "from_agent": agent,
                "to_agent": {"type": "string"},
                "note": {"type": "string"},
            },
            ["project", "from_agent", "to_agent", "note"],
        ),
        function(
            "add_lesson",
            "Append one lesson if this run earned one. Skip it otherwise.",
            {
                "project": project,
                "text": {"type": "string"},
                "agent": agent,
            },
            ["project", "text", "agent"],
        ),
    ]


class TurnSession:
    """One agent's turn. Writes are refused until read_context for that project."""

    def __init__(self, vault: Path, turn: Turn) -> None:
        self.vault = vault
        self.turn = turn
        self.read: set[str] = set()
        self.did: set[str] = set()

    def call(self, name: str, arguments: dict) -> str:
        try:
            result = self._call(name, arguments)
        except FleetError as exc:
            return f"error: {exc}"
        if result.startswith("refused:") or result.startswith("error:"):
            return result
        self.did.add(name)
        if name == "read_context":
            project = str(arguments.get("project", ""))
            if project:
                self.read.add(project)
        return result

    def _call(self, name: str, arguments: dict) -> str:
        writes = {"update_status", "write_handoff", "add_lesson"}
        if name in writes:
            project = str(arguments.get("project", ""))
            if project not in self.read:
                return f"refused: call read_context for {project or 'the project'} before writing."
            actor = str(arguments.get("agent") or arguments.get("from_agent") or "")
            if actor != self.turn.agent:
                who = actor or "an unnamed agent"
                return f"refused: this turn belongs to {self.turn.agent}, not {who}."
        if name == "read_context":
            packet = build_context(self.vault, str(arguments["project"]))
            return render_context(packet)
        if name == "read_decisions":
            return read_text(self.vault / "DECISIONS.md")
        if name == "update_status":
            path = set_status(
                self.vault,
                str(arguments["project"]),
                str(arguments["text"]),
                str(arguments["agent"]),
            )
            return f"updated {path.name}"
        if name == "write_handoff":
            path = write_handoff(
                self.vault,
                str(arguments["project"]),
                str(arguments["from_agent"]),
                str(arguments["to_agent"]),
                str(arguments["note"]),
            )
            return f"wrote {path.name}"
        if name == "add_lesson":
            _path, notice = add_lesson(
                self.vault,
                str(arguments["project"]),
                str(arguments["text"]),
                str(arguments["agent"]),
            )
            return notice
        return f"error: unknown tool {name}"


def _preview(text: str, limit: int = 320) -> str:
    stripped = text.strip()
    if len(stripped) <= limit:
        return stripped
    return stripped[:limit] + f"\n… ({len(stripped)} chars)"


def _enforce(session: TurnSession, lines: list[str]) -> None:
    turn = session.turn
    if "update_status" not in session.did:
        lines.append(f"[{turn.agent}] runner: no status update, writing one")
        lines.append(turn.status_body)
        lines.append(_preview(session.call("read_context", {"project": turn.project})))
        lines.append(
            _preview(
                session.call(
                    "update_status",
                    {"project": turn.project, "text": turn.status_body, "agent": turn.agent},
                )
            )
        )
    if "write_handoff" not in session.did:
        lines.append(f"[{turn.agent}] runner: no handoff, writing one")
        lines.append(
            _preview(
                session.call(
                    "write_handoff",
                    {
                        "project": turn.project,
                        "from_agent": turn.agent,
                        "to_agent": turn.next_agent,
                        "note": turn.handoff_note,
                    },
                )
            )
        )


def _assistant(message) -> dict:
    if hasattr(message, "model_dump"):
        data = message.model_dump(exclude_none=True)
        data["role"] = "assistant"
        allowed = {"role", "content", "tool_calls"}
        return {key: value for key, value in data.items() if key in allowed}
    return message


def run_grok_turn(session: TurnSession, client) -> list[str]:
    messages: list = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": session.turn.assignment},
    ]
    lines: list[str] = []
    for _round in range(6):
        completion = client.chat.completions.create(
            model=model_name(),
            messages=messages,
            tools=tool_specs(),
            reasoning_effort=reasoning_effort("low"),
        )
        message = completion.choices[0].message
        calls = list(message.tool_calls or [])
        if not calls:
            content = (message.content or "").strip()
            if content:
                lines.append(f"[{session.turn.agent}] {content}")
            break
        messages.append(_assistant(message))
        for call in calls:
            raw = call.function.arguments or "{}"
            try:
                arguments = json.loads(raw)
            except json.JSONDecodeError:
                arguments = {}
                result = "error: tool arguments were not JSON"
            else:
                if not isinstance(arguments, dict):
                    arguments = {}
                    result = "error: tool arguments must be an object"
                else:
                    result = session.call(call.function.name, arguments)
            shown = json.dumps(arguments, sort_keys=True, ensure_ascii=False)
            lines.append(f"[{session.turn.agent}] tool {call.function.name} {shown}")
            lines.append(_preview(result))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    else:
        lines.append(f"[{session.turn.agent}] warning: stopped after 6 tool rounds")
    return lines


def run_day(vault: Path, *, offline: bool, client=None) -> str:
    decisions = vault / "DECISIONS.md"
    before = hashlib.sha256(decisions.read_bytes()).hexdigest()
    mode = "offline rehearsal" if offline else f"Grok tool loop · {model_name()}"
    lines = [
        "fleet-brain demo · one day, three agents, two projects",
        f"mode: {mode}",
        "protocol: read context, do the work, update STATUS, write a handoff",
        "",
    ]
    for turn in TURNS:
        session = TurnSession(vault, turn)
        lines.append(f"--- {turn.agent} · {turn.project} → {turn.next_agent} ---")
        if offline:
            for name, arguments in turn.script():
                result = session.call(name, arguments)
                shown = json.dumps(arguments, sort_keys=True, ensure_ascii=False)
                lines.append(f"[{turn.agent}] tool {name} {shown}")
                lines.append(_preview(result))
        else:
            if client is None:
                from fleet_brain.grok import get_client

                client = get_client()
            lines.extend(run_grok_turn(session, client))
        _enforce(session, lines)
        lines.append("")
    after = hashlib.sha256(decisions.read_bytes()).hexdigest()
    state = "unchanged" if before == after else "CHANGED"
    lines.append(f"decisions: {state} {before[:12]}")
    return "\n".join(lines).rstrip() + "\n"
