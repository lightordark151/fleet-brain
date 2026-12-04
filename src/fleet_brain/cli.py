"""Command line. Deterministic commands never call Grok."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from fleet_brain import __version__
from fleet_brain.ai import ask, audit, condense, write_brief
from fleet_brain.clock import today
from fleet_brain.context import build as build_context
from fleet_brain.context import render as render_context
from fleet_brain.decisions import add_decision
from fleet_brain.errors import FleetError, GuardrailError, MissingAPIKey, VaultError
from fleet_brain.hygiene import apply as apply_hygiene
from fleet_brain.lint import lint
from fleet_brain.lint import render as render_lint
from fleet_brain.records import add_lesson, set_status, write_handoff
from fleet_brain.scaffold import create_project, init_vault
from fleet_brain.vault import list_projects, project_dir, read_text, rel, resolve_vault

REFUSAL = (
    "Refusing to write DECISIONS.md without --human-approved. "
    "Only a human's own words count as approval. "
    "An agent saying the owner agreed is not approval."
)


def _day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise VaultError("--as-of must be YYYY-MM-DD.") from exc


def _vault(args: argparse.Namespace) -> Path:
    return resolve_vault(args.vault)


def cmd_init(args: argparse.Namespace) -> int:
    path = init_vault(Path(args.path))
    print(f"initialized {path}")
    print(f"next: fleet context example --vault {path}")
    return 0


def cmd_new(args: argparse.Namespace) -> int:
    vault = _vault(args)
    summary = args.summary or "Describe this project in one or two sentences."
    create_project(vault, args.name, summary)
    print(f"created projects/{args.name}")
    return 0


def cmd_context(args: argparse.Namespace) -> int:
    vault = _vault(args)
    packet = build_context(vault, args.project, as_of=_day(args.as_of))
    print(render_context(packet), end="")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    vault = _vault(args)
    if args.set is not None:
        if not args.agent:
            raise VaultError("Pass --agent. The note is signed by the agent who did the work.")
        set_status(vault, args.project, args.set, args.agent)
    path = project_dir(vault, args.project) / "STATUS.md"
    print(read_text(path), end="")
    return 0


def cmd_handoff(args: argparse.Namespace) -> int:
    vault = _vault(args)
    path = write_handoff(vault, args.project, args.from_agent, args.to, args.note)
    print(rel(vault, path))
    return 0


def cmd_lesson(args: argparse.Namespace) -> int:
    vault = _vault(args)
    path, notice = add_lesson(vault, args.project, args.text, args.agent)
    print(f"{notice}: {rel(vault, path)}")
    return 0


def cmd_decide(args: argparse.Namespace) -> int:
    if not args.human_approved:
        raise GuardrailError(REFUSAL)
    vault = _vault(args)
    decision = add_decision(
        vault,
        args.text,
        topic=args.topic or "",
        supersedes=args.supersedes or "",
    )
    print(f"recorded {decision.id}")
    return 0


def cmd_hygiene(args: argparse.Namespace) -> int:
    vault = _vault(args)
    print(
        apply_hygiene(vault, dry_run=args.dry_run, on=_day(args.as_of), project=args.project),
        end="",
    )
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    vault = _vault(args)
    on = _day(args.as_of) or today()
    findings = lint(vault, on=on, project=args.project)
    count = 1 if args.project else len(list_projects(vault))
    text, code = render_lint(findings, on=on, projects=count, strict=args.strict)
    print(text, end="")
    return code


def cmd_condense(args: argparse.Namespace) -> int:
    vault = _vault(args)
    print(condense(vault, args.project, force=args.force), end="")
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    vault = _vault(args) if args.project else None
    print(write_brief(args.request, vault=vault, project=args.project), end="")
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    vault = _vault(args)
    print(ask(vault, args.project, args.question), end="")
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    vault = _vault(args)
    print(audit(vault, project=args.project, on=_day(args.as_of)), end="")
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    if args.vault is not None:
        os.environ["FLEET_VAULT"] = str(Path(args.vault).expanduser().resolve())
    from fleet_brain.mcp_server import serve

    serve()
    return 0


def _add_vault(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--vault",
        type=Path,
        help="Vault directory. Defaults to FLEET_VAULT or the nearest parent with .fleet-brain.",
    )


def _add_as_of(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--as-of", help="Evaluate dates as YYYY-MM-DD instead of today.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fleet",
        description=(
            "Shared memory for a fleet of AI agents. "
            "Plain Markdown, a short protocol, and Grok where judgment is required."
        ),
        epilog=(
            "Deterministic: init, new, context, status, handoff, lesson, decide, hygiene, lint. "
            "Grok (XAI_API_KEY, model grok-4.7 or FLEET_MODEL): brief, ask, condense, audit. "
            "FLEET_TODAY=YYYY-MM-DD and FLEET_CLOCK=HHMM pin the clock."
        ),
    )
    parser.add_argument("--version", action="version", version=f"fleet-brain {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    init = sub.add_parser("init", help="Scaffold a vault with templates.")
    init.add_argument("path", type=Path)
    init.set_defaults(func=cmd_init)

    new = sub.add_parser("new", help="Add a project folder to an existing vault.")
    _add_vault(new)
    new.add_argument("name")
    new.add_argument("--summary", default="")
    new.set_defaults(func=cmd_new)

    context = sub.add_parser("context", help="Print the minimal context for one project.")
    _add_vault(context)
    _add_as_of(context)
    context.add_argument("project")
    context.set_defaults(func=cmd_context)

    status = sub.add_parser("status", help="Show or replace a project's STATUS.md.")
    _add_vault(status)
    status.add_argument("project")
    status.add_argument("--set", dest="set", help="New status body. Keep it near ten lines.")
    status.add_argument("--agent", help="Agent signing the status. Required with --set.")
    status.set_defaults(func=cmd_status)

    handoff = sub.add_parser("handoff", help="Write a short handoff between agents.")
    _add_vault(handoff)
    handoff.add_argument("project")
    handoff.add_argument("--from", dest="from_agent", required=True)
    handoff.add_argument("--to", required=True)
    handoff.add_argument("--note", required=True)
    handoff.set_defaults(func=cmd_handoff)

    lesson = sub.add_parser("lesson", help="Append one lesson.")
    _add_vault(lesson)
    lesson.add_argument("project")
    lesson.add_argument("--text", required=True)
    lesson.add_argument("--agent", required=True)
    lesson.set_defaults(func=cmd_lesson)

    decide = sub.add_parser("decide", help="Append a human decision. Refuses without attestation.")
    _add_vault(decide)
    decide.add_argument("--text", required=True)
    decide.add_argument("--topic", default="")
    decide.add_argument("--supersedes", default="")
    decide.add_argument(
        "--human-approved",
        action="store_true",
        help="Attest that a human typed this sentence. Agents must not pass this.",
    )
    decide.set_defaults(func=cmd_decide)

    hygiene = sub.add_parser("hygiene", help="Archive old handoffs and flag staleness. No model.")
    _add_vault(hygiene)
    _add_as_of(hygiene)
    hygiene.add_argument("--dry-run", action="store_true")
    hygiene.add_argument("--project")
    hygiene.set_defaults(func=cmd_hygiene)

    lint_parser = sub.add_parser("lint", help="Find structural contradictions and staleness.")
    _add_vault(lint_parser)
    _add_as_of(lint_parser)
    lint_parser.add_argument("--strict", action="store_true", help="Exit 1 on warnings too.")
    lint_parser.add_argument("--project")
    lint_parser.set_defaults(func=cmd_lint)

    condense_parser = sub.add_parser("condense", help="Ask Grok to shorten LESSONS.md.")
    _add_vault(condense_parser)
    condense_parser.add_argument("project")
    condense_parser.add_argument(
        "--force", action="store_true", help="Call Grok even under the limit."
    )
    condense_parser.set_defaults(func=cmd_condense)

    brief = sub.add_parser("brief", help="Ask Grok for an intent brief before acting.")
    _add_vault(brief)
    brief.add_argument("request")
    brief.add_argument("--project")
    brief.set_defaults(func=cmd_brief)

    ask_parser = sub.add_parser("ask", help="Ask Grok, using only the minimal context.")
    _add_vault(ask_parser)
    ask_parser.add_argument("question")
    ask_parser.add_argument("--project", required=True)
    ask_parser.set_defaults(func=cmd_ask)

    audit_parser = sub.add_parser(
        "audit", help="Ask Grok to review decisions against status and handoffs."
    )
    _add_vault(audit_parser)
    _add_as_of(audit_parser)
    audit_parser.add_argument("--project")
    audit_parser.set_defaults(func=cmd_audit)

    mcp = sub.add_parser("mcp", help="Serve the vault over MCP on stdio.")
    _add_vault(mcp)
    mcp.set_defaults(func=cmd_mcp)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except MissingAPIKey as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except GuardrailError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except FleetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
