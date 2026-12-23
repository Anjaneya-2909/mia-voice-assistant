"""Per-resident, version-specific attendance; independent of publication and reminder ACK."""
from datetime import date, timezone
from typing import Literal

from .reminders import start_instant

ParticipationStatus = Literal["scheduled", "in_progress", "completed", "cancelled", "not_attended"]
PARTICIPATION_LABELS = {
    "scheduled": "Geplant",
    "in_progress": "Läuft",
    "completed": "Abgeschlossen",
    "cancelled": "Teilnahme abgesagt",
    "not_attended": "Nicht teilgenommen",
}

def has_started(activity, now):
    if not activity["start_time"]:
        return date.fromisoformat(activity["date"]) <= now.date()
    instant = start_instant(activity["date"], activity["start_time"])
    return instant is not None and now.astimezone(timezone.utc) >= instant

def current_participation(connection, activity, resident_id):
    row = connection.execute("""
        SELECT status, revision, updated_time FROM activity_participation
        WHERE activity_id=? AND activity_version=? AND resident_id=?
    """, (activity["id"], activity["version"], resident_id)).fetchone()
    return dict(row) if row else {"status": "scheduled", "revision": 0, "updated_time": None}
