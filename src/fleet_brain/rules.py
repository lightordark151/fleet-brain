"""Protocol constants and the small text checks shared by CLI, lint, and MCP."""

from __future__ import annotations

import re

# Handoffs older than this many days are archived. Age is (today - date).days,
# and a handoff is too old when that value is greater than 14.
HANDOFF_MAX_AGE_DAYS = 14

# Even when every handoff is recent, only the newest 20 stay in handoffs/.
HANDOFF_KEEP_NEWEST = 20

# LESSONS.md is kept at or under this many lines. `fleet condense` (Grok) does
# the rewrite; `fleet hygiene` only flags the overflow.
LESSONS_MAX_LINES = 40

# STATUS.md is about ten lines. Writes are refused past this hard cap.
STATUS_MAX_LINES = 12

# A STATUS file is stale when its Updated date is this many days before today,
# or older. Age >= 7 is stale.
STATUS_STALE_DAYS = 7

# A handoff note, not counting the heading, stays short.
HANDOFF_NOTE_MAX_LINES = 20

# How many of the newest handoffs `fleet audit` sends to Grok per project.
AUDIT_HANDOFFS = 3

# Per-file clip inside a Grok packet, so one runaway note cannot eat the call.
PACKET_FILE_CHARS = 4000

PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
AGENT_RE = re.compile(r"^[a-z][a-z0-9-]{0,32}$")
TOPIC_RE = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
DECISION_ID_RE = re.compile(r"^D-\d{3,}$")

# An agent saying any of these is not approval. Only DECISIONS.md, written with
# an explicit human attestation, counts.
APPROVAL_LAUNDRY = re.compile(
    r"("
    r"the owner agreed"
    r"|owner agreed"
    r"|human approved"
    r"|got approval"
    r"|owner said (?:yes|ok|okay)"
    r"|approved by (?:the )?owner"
    r"|owner has approved"
    r"|owner signed off"
    r"|as agreed with the owner"
    r")",
    re.IGNORECASE,
)

# Progress questions belong to STATUS.md, not to a message between agents.
PROGRESS_PING = re.compile(
    r"("
    r"what(?:'s| is) the status"
    r"|any update\??"
    r"|how is it going"
    r"|just checking in"
    r"|are you done"
    r"|ping(?:ing)? you for (?:a )?status"
    r")",
    re.IGNORECASE,
)

DECISION_CITE = re.compile(r"\b(D-\d{3,})\b")


def estimate_tokens(text: str) -> int:
    """Rough upper bound: about four characters per token. Not a tokenizer."""
    if not text:
        return 0
    return (len(text) + 3) // 4


def line_count(text: str) -> int:
    if text == "":
        return 0
    return len(text.splitlines())


def one_line(text: str) -> str:
    return " ".join(text.split())


def clip(text: str, limit: int = PACKET_FILE_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… clipped at {limit} characters\n"


def check_agent(name: str) -> str:
    from fleet_brain.errors import VaultError

    if not AGENT_RE.fullmatch(name):
        raise VaultError(
            "Agent names use lowercase letters, numbers, and hyphens, and start with a letter."
        )
    return name


def check_topic(topic: str) -> str:
    from fleet_brain.errors import VaultError

    if topic and not TOPIC_RE.fullmatch(topic):
        raise VaultError(
            "Topics use lowercase letters, numbers, and hyphens, and start with a letter."
        )
    return topic


def assert_no_fake_approval(text: str) -> None:
    from fleet_brain.errors import GuardrailError

    match = APPROVAL_LAUNDRY.search(text)
    if match:
        raise GuardrailError(
            f"Refusing to record {match.group(0)!r}. "
            "Only a human's own words in DECISIONS.md count as approval. "
            "An agent saying the owner agreed is not approval."
        )
