"""Grok via the xAI API's OpenAI-compatible endpoint.

Default model is grok-4.7. Override with FLEET_MODEL. The key is read from
XAI_API_KEY and is never written to disk by this package.
"""

from __future__ import annotations

import os
from typing import TypeVar

from pydantic import BaseModel

from fleet_brain.errors import GrokError, MissingAPIKey

BASE_URL = "https://api.x.ai/v1"
DEFAULT_MODEL = "grok-4.7"
EFFORTS = {"low", "medium", "high", "xhigh"}

T = TypeVar("T", bound=BaseModel)

# Tests inject a client here. Production leaves it unset.
_factory = None


def set_client_factory(factory) -> None:
    global _factory
    _factory = factory


def model_name() -> str:
    name = os.environ.get("FLEET_MODEL", "").strip() or DEFAULT_MODEL
    if any(char in name for char in "\r\n"):
        raise GrokError("FLEET_MODEL must be a single line.")
    return name


def reasoning_effort(default: str) -> str:
    value = os.environ.get("FLEET_REASONING_EFFORT", "").strip() or default
    if value not in EFFORTS:
        raise GrokError(f"FLEET_REASONING_EFFORT must be one of {', '.join(sorted(EFFORTS))}.")
    return value


def timeout_seconds() -> float:
    raw = os.environ.get("FLEET_TIMEOUT", "").strip()
    if not raw:
        return 120.0
    try:
        value = float(raw)
    except ValueError as exc:
        raise GrokError("FLEET_TIMEOUT must be a number of seconds.") from exc
    if value <= 0:
        raise GrokError("FLEET_TIMEOUT must be a number of seconds.")
    return value


def redact(message: str) -> str:
    key = os.environ.get("XAI_API_KEY", "").strip()
    if key and key in message:
        return message.replace(key, "***")
    return message


def api_key() -> str:
    key = os.environ.get("XAI_API_KEY", "").strip()
    if not key:
        raise MissingAPIKey(
            "XAI_API_KEY is not set. Export it to use Grok "
            "(`fleet brief`, `fleet ask`, `fleet condense`, `fleet audit`, `fleet mcp` brief). "
            "Deterministic commands do not need a key."
        )
    return key


def get_client():
    key = api_key()
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise GrokError("The openai package is required. Install fleet-brain.") from exc
    return OpenAI(api_key=key, base_url=BASE_URL, timeout=timeout_seconds())


def resolve_client(client):
    if client is not None:
        return client
    if _factory is not None:
        return _factory()
    return get_client()


def structured(
    client, messages: list[dict[str, str]], response_model: type[T], *, effort: str
) -> T:
    """Call chat.completions.parse (or the legacy beta helper) and return the model."""
    bound = resolve_client(client)
    kwargs = {
        "model": model_name(),
        "messages": messages,
        "response_format": response_model,
        "reasoning_effort": reasoning_effort(effort),
    }
    try:
        completions = bound.chat.completions
        parse = getattr(completions, "parse", None)
        if parse is None:
            parse = bound.beta.chat.completions.parse
        completion = parse(**kwargs)
        message = completion.choices[0].message
        parsed = getattr(message, "parsed", None)
        if parsed is None:
            refusal = getattr(message, "refusal", None) or "empty response"
            raise GrokError(f"Grok returned no structured result ({refusal}).")
        if isinstance(parsed, response_model):
            return parsed
        return response_model.model_validate(parsed)
    except (GrokError, MissingAPIKey):
        raise
    except Exception as exc:
        raise GrokError(redact(str(exc))) from exc
