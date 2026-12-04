# Changelog

## 0.1.0 — 2026-12-04

First public cut.

- Vault scaffold, minimal context, status, handoffs, lessons, and human decisions.
- Deterministic hygiene and lint (no model): archive rules, staleness, superseded citations, approval laundering.
- Grok commands on the xAI API (`grok-4.7` by default): `brief`, `ask`, `condense`, `audit`, using structured outputs.
- MCP server with the same write guardrails, including a refusal to edit `DECISIONS.md` without `human_approved`.
- Offline and Grok-driven demo of one day across three fictional agents.
