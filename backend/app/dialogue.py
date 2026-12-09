import re
from datetime import date, datetime, timedelta
from typing import Literal


Intent = Literal[
    "activities",
    "meals",
    "date",
    "repeat",
    "stop",
    "follow_up",
    "help",
    "unknown",
]


def resolve_date(text: str, today: date | None = None) -> date:
    today = today or date.today()
    normalized = text.lower()
    # "Guten Morgen" is a greeting not a question about tommorow
    normalized = normalized.replace("guten morgen", "")
    # "heute Morgen"  means "today morning" so treat it as today
    normalized = normalized.replace("heute morgen", "heute")
    if "übermorgen" in normalized:
        return today + timedelta(days=2)
    if "morgen" in normalized:
        return today + timedelta(days=1)
    if "gestern" in normalized:
        return today - timedelta(days=1)

    match = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})?", normalized)
    if match:
        day, month = int(match.group(1)), int(match.group(2))
        year = int(match.group(3)) if match.group(3) else today.year
        try:
            return date(year, month, day)
        except ValueError:
            pass
    return today


def recognize_intent(text: str) -> Intent:
    normalized = text.lower().strip()

    if any(word in normalized for word in ("hilfe", "helfen", "gesundheit", "arzt", "sturz", "medikament")):
        return "help"
    if any(word in normalized for word in ("wiederholen", "noch einmal", "repeat")):
        return "repeat"
    if any(word in normalized for word in ("stopp", "aufhören", "halt")):
        return "stop"
    if any(word in normalized for word in ("danach", "nächste", "weiter")):
        return "follow_up"
    if any(word in normalized for word in ("essen", "mittag", "abendessen", "mahlzeit", "menu", "menü")):
        return "meals"
    if any(word in normalized for word in ("aktivität", "aktivitäten", "programm", "passiert", "gibt es")):
        return "activities"
    if any(word in normalized for word in ("welcher tag", "welchen tag", "welches datum", "welcher datum")):
        return "date"
    return "unknown"
