"""Calendar dates and wall-clock times for the German care-home prototype."""
from datetime import datetime
from zoneinfo import ZoneInfo

CARE_TIMEZONE = ZoneInfo("Europe/Berlin")


def local_now():
    return datetime.now(CARE_TIMEZONE)


def local_today():
    return local_now().date()
