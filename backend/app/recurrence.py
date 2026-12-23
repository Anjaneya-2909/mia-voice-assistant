"""Finite calendar recurrence for the MIA demonstration schedule."""
from datetime import date, timedelta
from typing import Literal

Frequency = Literal["none", "daily", "weekly", "monthly"]
Priority = Literal["low", "normal", "high"]
MAX_RECURRENCE_DAYS = 365


def occurrence_dates(start: date, frequency: Frequency, until: date | None) -> list[date]:
    """Inclusive dates. Monthly recurrence keeps the original day, skipping invalid months."""
    if frequency == "none":
        if until is not None:
            raise ValueError("Recurrence end is only allowed for a repeating activity")
        return [start]
    if until is None:
        raise ValueError("Recurrence end is required")
    if not 0 <= (until - start).days <= MAX_RECURRENCE_DAYS:
        raise ValueError("Recurrence end must be between the start date and 365 days later")
    if frequency not in ("daily", "weekly", "monthly"):
        raise ValueError("Unknown recurrence frequency")
    result = []
    # Iterate calendar days, not timezone aware timestamps, to preserve local time across DST.
    for offset in range((until - start).days + 1):
        day = start + timedelta(days=offset)
        if frequency == "daily" or (frequency == "weekly" and offset % 7 == 0) or (
            frequency == "monthly" and day.day == start.day
        ):
            result.append(day)
    return result
