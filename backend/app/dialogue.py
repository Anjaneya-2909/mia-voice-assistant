import re
from .clock import local_today
from datetime import date, timedelta
from typing import Literal
from .formatting import MONTHS, ORDINAL_DAYS

Intent = Literal['activities', 'meals', 'date', 'repeat', 'stop', 'follow_up', 'next_activity', 'help', 'greeting', 'unknown']


def normalize(text: str) -> str:
    return ' '.join(text.casefold().split())


def extract_meal_type(text: str) -> str | None:
    text = normalize(text)
    matches = [name for name, pattern in (
        ('Frühstück', r'\b(?:frühstück\w*|fruehstueck\w*)\b'),
        ('Mittagessen', r'\b(?:mittagessen|mittag|mittags)\b'),
        ('Abendessen', r'\b(?:abendessen|abendbrot)\b'),
    ) if re.search(pattern, text)]
    return matches[0] if len(matches) == 1 else None


def extract_period(text: str) -> tuple[str, str] | None:
    text = normalize(text)
    for pattern, bounds in ((r'\b(?:vormittag\w*|morgens|am morgen|heute morgen)\b', ('06:00', '12:00')), (r'\bnachmittag\w*\b', ('12:00', '18:00')), (r'\b(?:abend|abends)\b', ('18:00', '24:00'))):
        if re.search(pattern, text):
            return bounds
    return None


def has_explicit_date(text: str) -> bool:
    text = normalize(text)
    return bool(re.search(
        r"\b(?:heute|morgen|übermorgen|uebermorgen|gestern|vorgestern)\b"
        r"|\d{1,2}\.\d{1,2}|\d{4}-\d{2}-\d{2}"
        r"|\b(?:" + "|".join(m.casefold() for m in MONTHS) + r")\b", text
    ))


def resolve_date(text: str, today: date | None = None) -> date:
    today = today or local_today()
    text = normalize(text)
    match = re.search(r'\b\d{4}-\d{2}-\d{2}\b', text)
    if match:
        return date.fromisoformat(match.group())
    match = re.search(r'\b(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\b', text)
    if match:
        return date(int(match[3] or today.year), int(match[2]), int(match[1]))
    # Whisper may produce either "24. Dezember" or "vierundzwanzigsten Dezember".
    for month, name in enumerate(MONTHS, 1):
        match = re.search(r"\b(\d{1,2}|[a-zäöüß]+)\.?\s+" + name.casefold() + r"(?:\s+(\d{4}))?\b", text)
        if match:
            word = match[1]
            day = int(word) if word.isdigit() else next(
                (i for i, ordinal in enumerate(ORDINAL_DAYS, 1)
                 if word in (ordinal, ordinal+"n", ordinal+"r", ordinal+"s")), None)
            if day is not None:
                return date(int(match[2] or today.year), month, day)
    if any(re.search(r"\b" + name.casefold() + r"\b", text) for name in MONTHS):
        raise ValueError("Please specify a calendar day")
    text = re.sub(r"\b(?:heute morgen|am morgen)\b", "heute", text)
    for word, offset in [('übermorgen', 2), ('uebermorgen', 2), ('vorgestern', -2), ('morgen', 1), ('gestern', -1), ('heute', 0)]:
        if re.search(r'\b' + word + r'\b', text):
            return today + timedelta(days=offset)
    return today


def recognize_intent(text: str) -> Intent:
    text = normalize(text)
    if re.search(
    r'\b(?:hilfe|helfen|gesundheit|arzt|ärztin|aerztin|'
    r'sturz|gestürzt|gesturzt|gestuerzt|gefallen|hingefallen|'
    r'schmerzen|notfall|medikament\w*|tablette\w*|'
    r'pflegekraft|pflegekräfte|pflegekraefte|pflegepersonal|'
    r'rufklingel|verletzt|verletzung\w*)\b',
    text
):
     return 'help'
    if re.search(r'\b(?:wiederholen|noch einmal|noch mal|nochmal|repeat)\b', text):
        return 'repeat'
    if re.search(r'\b(?:stopp|stop|aufhören|halt)\b', text):
        return 'stop'
    if re.search(r'\b(?:welcher tag|welchen tag|welches datum|welcher datum|welcher wochentag|wie vielte)\b', text):
        return 'date'
    if extract_meal_type(text) or re.search(r'\b(?:essen|mahlzeit\w*|menu|menü|speiseplan|frühstück\w*|mittagessen|abendessen)\b', text):
        return 'meals'
    if re.search(r'\b(?:als nächstes|als naechstes|nächste[rsn]? (?:aktivität|termin|veranstaltung)|naechste[rsn]? (?:aktivitaet|termin|veranstaltung))\b', text):
        return 'next_activity'
    if extract_period(text):
        return 'activities'
    if re.search(r'\b(?:danach|nächste\w*|weiter)\b', text):
        return 'follow_up'
    if re.search(r'\b(?:aktivität\w*|programm|passiert|gibt es|veranstaltung\w*|tagesplan|angebote|geplant|findet statt)\b', text):
        return 'activities' 
    if re.fullmatch(r"(?:hallo|guten morgen|guten tag|guten abend|hi|servus)(?:[ ,]+mia)?[.!? ]*", text):
        return 'greeting'
    return 'unknown' 
