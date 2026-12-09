
"""Automated tests for the research-informed dataset importer."""

from datetime import date

import pytest

from backend.app import db as database
from backend.app.seed import (
    load_json,
    resolve_weekday,
    seed_residents,
    seed_activities,
    seed_meals,
)


REFERENCE_DATE = date(2026, 12, 8)


@pytest.fixture
def demo_database(tmp_path, monkeypatch):
    """Create an isolated temporary database for testing."""

    db_path = tmp_path / "test_seed.db"

    monkeypatch.setattr(database, "DB_PATH", str(db_path))

    database.init_db()

    with database.db() as connection:
        connection.execute("DELETE FROM activities")
        connection.execute("DELETE FROM meals")

    return db_path


def import_dataset(connection):
    """Import all three operational datasets."""

    residents = load_json("residents.json")
    activities = load_json("activities.json")
    meals = load_json("meals.json")

    resident_ids, resident_count = seed_residents(
        connection, residents
    )

    activity_count = seed_activities(
        connection,
        activities,
        resident_ids,
        REFERENCE_DATE,
    )

    meal_count = seed_meals(
        connection,
        meals,
        REFERENCE_DATE,
    )

    return resident_count, activity_count, meal_count


def test_dataset_sizes():
    """Verify the expected number of dataset records."""

    assert len(load_json("residents.json")) == 3
    assert len(load_json("activities.json")) == 38
    assert len(load_json("meals.json")) == 14


def test_weekday_conversion():
    """Verify conversion from weekday to calendar date."""

    assert resolve_weekday(0, REFERENCE_DATE) == "2026-12-07"
    assert resolve_weekday(1, REFERENCE_DATE) == "2026-12-08"
    assert resolve_weekday(6, REFERENCE_DATE) == "2026-12-13"


def test_invalid_weekday():
    """Reject invalid weekday values."""

    with pytest.raises(ValueError):
        resolve_weekday(7, REFERENCE_DATE)

    with pytest.raises(ValueError):
        resolve_weekday(-1, REFERENCE_DATE)


def test_seed_import(demo_database):
    """Verify that all expected records are imported."""

    with database.db() as connection:

        counts = import_dataset(connection)

        assert counts == (3, 38, 14)

        for table, expected in [
            ("residents", 3),
            ("activities", 38),
            ("meals", 14),
        ]:
            actual = connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            assert actual == expected


def test_seed_idempotency(demo_database):
    """Verify that repeated imports do not create duplicates."""

    with database.db() as connection:
        assert import_dataset(connection) == (3, 38, 14)

    with database.db() as connection:
        assert import_dataset(connection) == (0, 0, 0)

        assert connection.execute(
            "SELECT COUNT(*) FROM activities"
        ).fetchone()[0] == 38


def test_resident_activity_assignments(demo_database):
    """Verify shared and resident-specific activity assignments."""

    with database.db() as connection:

        import_dataset(connection)

        shared = connection.execute(
            """
            SELECT COUNT(*) FROM activities
            WHERE resident_id IS NULL
            """
        ).fetchone()[0]

        assert shared == 35

        personal = connection.execute(
            """
            SELECT r.preferred_name, a.title
            FROM activities a
            JOIN residents r ON a.resident_id = r.id
            """
        ).fetchall()

        assignments = {
            row["preferred_name"]: row["title"]
            for row in personal
        }

        assert len(personal) == 3

        assert assignments == {
            "Erika": "Persönliche Rätselrunde",
            "Helga": "Persönliche Musikzeit",
            "Karl": "Persönliche Spielrunde",
        }


def test_database_integrity(demo_database):
    """Verify database integrity and foreign key relationships."""

    with database.db() as connection:

        import_dataset(connection)

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        assert integrity == "ok"
        assert len(violations) == 0
