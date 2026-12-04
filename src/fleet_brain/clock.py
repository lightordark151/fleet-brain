"""Clock used by every dated write.

FLEET_TODAY=YYYY-MM-DD and FLEET_CLOCK=HHMM pin the clock for tests and demos.
Times are UTC.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone

from fleet_brain.errors import VaultError


def now() -> datetime:
    raw_day = os.environ.get("FLEET_TODAY", "").strip()
    raw_clock = os.environ.get("FLEET_CLOCK", "").strip()
    if not raw_day:
        return datetime.now(timezone.utc)
    try:
        day = date.fromisoformat(raw_day)
    except ValueError as exc:
        raise VaultError("FLEET_TODAY must be YYYY-MM-DD.") from exc
    if raw_clock:
        if len(raw_clock) != 4 or not raw_clock.isdigit():
            raise VaultError("FLEET_CLOCK must be HHMM.")
        hour, minute = int(raw_clock[:2]), int(raw_clock[2:])
        if hour > 23 or minute > 59:
            raise VaultError("FLEET_CLOCK must be HHMM.")
    else:
        hour, minute = 12, 0
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def today() -> date:
    return now().date()
