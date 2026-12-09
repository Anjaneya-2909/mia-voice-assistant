from datetime import date

from backend.app.dialogue import recognize_intent, resolve_date


def test_activity_intent():
    assert recognize_intent("Was gibt es heute für Aktivitäten?") == "activities"


def test_meal_intent():
    assert recognize_intent("Was gibt es zum Mittagessen?") == "meals"


def test_help_intent_has_priority():
    assert recognize_intent("Ich brauche Hilfe beim Essen") == "help"


def test_tomorrow_date_resolution():
    today = date(2026, 11, 30)
    assert resolve_date("Was gibt es morgen?", today).isoformat() == "2026-12-01"


def test_explicit_date_resolution():
    today = date(2026, 11, 30)
    assert resolve_date("Was passiert am 24.12.2026?", today).isoformat() == "2026-12-24"

def test_guten_morgen_greeting_is_today():
    today = date(2026, 11, 30)
    assert resolve_date("Guten morgen, was gibt es heute?",
                        today).isoformat() == "2026-11-30"


def test_heute_morgen_is_today():
    today = date(2026, 11, 30)
    assert resolve_date("Was gibt es heute Morgen?",
                        today).isoformat() == "2026-11-30"


def test_guten_morgen_with_morgen_question_is_tomorrow():
    today = date(2026, 11, 30)
    assert resolve_date("Guten Morgen, was gibt es morgen?",
                        today).isoformat() == "2026-12-01"


def test_day_after_tomorrow_date_resolution():
    today = date(2026, 11, 30)
    assert resolve_date("Was gibt es übermorgen?",
                        today).isoformat() == "2026-12-02"
