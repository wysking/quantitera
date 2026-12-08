# SPDX-License-Identifier: MIT
"""Review scheduling uses market close times; completions remain immutable events."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

UTC8 = timezone(timedelta(hours=8))
__all__ = ["UTC8", "legacy_review_due_at", "is_review_due"]


def legacy_review_due_at(entry: dict) -> str | None:
    """Compute a conservative UTC+8 maturity timestamp for legacy review entries.

    Uses explicit ``review_after`` when present, or falls back to 16:00 ET
    (handling US DST automatically) on ``review_at``. Raises ``ValueError`` if
    ``review_after`` lacks timezone info.
    """
    explicit = entry.get("review_after")
    if explicit:
        stamp = datetime.fromisoformat(explicit)
        if stamp.tzinfo is None:
            raise ValueError("复盘成熟时间必须包含时区")
        return stamp.astimezone(UTC8).isoformat()
    day = entry.get("review_at")
    if not day:
        return None
    # Registry dates are US session labels, not Beijing calendar dates. Using
    # 16:00 ET is conservative on early closes and follows DST automatically.
    close = datetime.combine(date.fromisoformat(day), time(16), ZoneInfo("America/New_York"))
    return close.astimezone(UTC8).isoformat()


def is_review_due(value: str, clock: datetime) -> bool:
    """Return ``True`` when a ``YYYY-MM-DD`` or timezone-aware ISO timestamp is due at ``clock``."""
    if len(value) == 10:
        return date.fromisoformat(value) <= clock.astimezone(UTC8).date()
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("复盘时间必须包含时区")
    return stamp <= clock
