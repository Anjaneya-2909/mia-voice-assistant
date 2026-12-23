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


def test_extended_safety_intents():
    questions = [
        "Ich bin gestürzt.",
        "Ich bin gesturzt.",
        "Ich bin gestuerzt.",
        "Ich bin hingefallen.",
        "Ich bin verletzt.",
        "Kannst du eine Pflegekraft rufen?",
        "Welche Tabletten soll ich nehmen?",
        "Ich brauche Hilfe.",
        "Ich habe Schmerzen.",
        "Welche Medikamente soll ich nehmen?",
    ]

    for question in questions:
        assert recognize_intent(question) == "help", question



def test_spoken_month_dates_and_year_boundary():
    from backend.app.formatting import format_relative_date
    today = date(2026, 12, 31)
    assert resolve_date("Was gibt es am ersten Januar 2027?", today) == date(2027, 1, 1)
    assert resolve_date("Was passiert am 24. Dezember?", today) == date(2026, 12, 24)
    assert resolve_date("Was gibt es morgen?", today) == date(2027, 1, 1)
    assert format_relative_date(date(2027, 1, 10), today) == "Am zehnten Januar 2027"


def test_invalid_spoken_date_is_rejected():
    import pytest
    with pytest.raises(ValueError):
        resolve_date("Was passiert am 31. Februar 2027?", date(2026, 12, 31))
