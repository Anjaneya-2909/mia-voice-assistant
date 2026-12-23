"""Non-emergency activity reminders using the care home's Berlin-local calendar."""
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from .clock import CARE_TIMEZONE

ReminderMinutes = Literal[0, 5, 10, 15, 30, 60]
GRACE_MINUTES = 5


def start_instant(day: str, clock: str) -> datetime | None:
    """Return UTC activity start; skip nonexistent spring-forward wall times.

    Ambiguous autumn times refer to the first occurrence of that local time.
    """
    try:
        wall = datetime.combine(date.fromisoformat(day), time.fromisoformat(clock))
        local = wall.replace(tzinfo=CARE_TIMEZONE, fold=0)
        instant = local.astimezone(timezone.utc)
        if instant.astimezone(CARE_TIMEZONE).replace(tzinfo=None) != wall:
            return None
        return instant
    except (ValueError, TypeError, OverflowError):
        return None


def due_reminder(row, now: datetime) -> dict | None:
    lead = row["reminder_minutes"]
    if lead is None or not row["start_time"]:
        return None
    start = start_instant(row["date"], row["start_time"])
    if start is None:
        return None
    # All comparisons and elapsed-minute arithmetic use UTC, including DST changes.
    now = now.astimezone(timezone.utc)
    if not start - timedelta(minutes=lead) <= now < start + timedelta(minutes=GRACE_MINUTES):
        return None
    title = row["title"]
    location = row["location"] or ""
    when = "Heute" if date.fromisoformat(row["date"]) == now.astimezone(CARE_TIMEZONE).date() else "Morgen" if start > now else "Gestern"
    prefix = "Wichtige Erinnerung" if row["priority"] == "high" else "Erinnerung"
    text = f"{prefix}: {when} um {row['start_time']} Uhr: {title}"
    if location:
        text += f" – {location}"
    text += "."
    return {
        "activity_id": row["id"], "version": row["version"], "title": title,
        "date": row["date"], "start_time": row["start_time"], "location": location,
        "priority": row["priority"], "reminder_minutes": lead,
        "text": text[:3900], "expires_at": (start + timedelta(minutes=GRACE_MINUTES)).isoformat(),
    }
