"""Errors raised by the vault, the guardrails, and the Grok client."""

from __future__ import annotations


class FleetError(Exception):
    """Base error. The CLI prints these without a traceback."""


class VaultError(FleetError):
    """The vault is missing, malformed, or the request does not fit the protocol."""


class GuardrailError(FleetError):
    """A write was refused because it would break the approval or scope rules."""


class GrokError(FleetError):
    """The xAI API call failed, or the model returned something we will not use."""


class MissingAPIKey(GrokError):
    """XAI_API_KEY is unset. Deterministic commands do not raise this."""
