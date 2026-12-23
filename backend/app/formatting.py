
from datetime import date
from .clock import local_today


MONTHS = (
    "Januar", "Februar", "März", "April",
    "Mai", "Juni", "Juli", "August",
    "September", "Oktober", "November", "Dezember"
)

ORDINAL_DAYS = (
    "erste", "zweite", "dritte", "vierte",
    "fünfte", "sechste", "siebte", "achte",
    "neunte", "zehnte", "elfte", "zwölfte",
    "dreizehnte", "vierzehnte", "fünfzehnte",
    "sechzehnte", "siebzehnte", "achtzehnte",
    "neunzehnte", "zwanzigste", "einundzwanzigste",
    "zweiundzwanzigste", "dreiundzwanzigste",
    "vierundzwanzigste", "fünfundzwanzigste",
    "sechsundzwanzigste", "siebenundzwanzigste",
    "achtundzwanzigste", "neunundzwanzigste",
    "dreißigste", "einunddreißigste"
)


def format_date_for_speech(
    target_date: date,
    ending: str = "n"
) -> str:
    """Format a date for natural German speech."""
    day = ORDINAL_DAYS[target_date.day - 1]
    month = MONTHS[target_date.month - 1]

    return f"{day}{ending} {month}"

def format_relative_date(
    target_date: date,
    reference_date: date | None = None
) -> str:
    """Return a natural German date expression."""

    reference_date = reference_date or local_today()
    difference = (target_date - reference_date).days

    relative_dates = {
        -2: "Vorgestern",
        -1: "Gestern",
        0: "Heute",
        1: "Morgen",
        2: "Übermorgen",
    }

    if difference in relative_dates:
        return relative_dates[difference]

    return f"Am {format_date_for_speech(target_date)}" + (f" {target_date.year}" if target_date.year != reference_date.year else "")
