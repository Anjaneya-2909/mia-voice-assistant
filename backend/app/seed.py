
"""Import research-informed synthetic data into the MIA demo database."""

import json
from .clock import local_today
from datetime import date, timedelta
from pathlib import Path

from .db import DB_PATH, db, init_db


ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"


def load_json(filename):
    """Load a synthetic dataset from a JSON file."""
    with (DATA_DIR / filename).open("r", encoding="utf-8") as file:
        records = json.load(file)

    if not isinstance(records, list):
        raise ValueError(f"{filename} must contain a list.")

    if any(record.get("synthetic") is not True for record in records):
        raise ValueError(f"{filename} contains non-synthetic records.")

    return records


def resolve_weekday(weekday, reference_date):
    """Convert weekday number into a calendar date."""
    if type(weekday) is not int or not 0 <= weekday <= 6:
        raise ValueError(f"Invalid weekday: {weekday}")

    monday = reference_date - timedelta(
        days=reference_date.weekday()
    )

    return (monday + timedelta(days=weekday)).isoformat()


def seed_residents(connection, residents):
    """Import fictional residents and map their IDs."""
    resident_ids = {}
    created = 0

    for resident in residents:
        existing = connection.execute(
            """
            SELECT id FROM residents
            WHERE full_name = ? AND room_number = ?
            """,
            (
                resident["full_name"],
                resident["room_number"],
            ),
        ).fetchone()

        if existing:
            resident_ids[resident["key"]] = existing["id"]
            continue

        cursor = connection.execute(
            """
            INSERT INTO residents (
                full_name,
                age,
                room_number,
                preferred_name,
                preferred_language,
                voice_rate,
                voice_volume,
                created_time,
                updated_time
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                datetime('now'),
                datetime('now')
            )
            """,
            (
                resident["full_name"],
                resident["age"],
                resident["room_number"],
                resident["preferred_name"],
                resident["preferred_language"],
                resident["voice_rate"],
                resident["voice_volume"],
            ),
        )

        resident_ids[resident["key"]] = cursor.lastrowid
        created += 1

    return resident_ids, created


def seed_activities(
    connection, activities, resident_ids, reference_date
):
    """Import shared and resident-specific activities."""
    created = 0

    for activity in activities:
        activity_date = resolve_weekday(
            activity["weekday"], reference_date
        )

        resident_key = activity.get("resident_key")

        resident_id = (
            resident_ids[resident_key]
            if resident_key is not None
            else None
        )

        existing = connection.execute(
            """
            SELECT id FROM activities
            WHERE title = ?
              AND date = ?
              AND start_time = ?
              AND resident_id IS ?
            """,
            (
                activity["title"],
                activity_date,
                activity["start_time"],
                resident_id,
            ),
        ).fetchone()

        if existing:
            continue

        connection.execute(
            """
            INSERT INTO activities (
                title,
                description,
                date,
                start_time,
                end_time,
                location,
                status,
                resident_id,
                updated_time
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?,
                datetime('now')
            )
            """,
            (
                activity["title"],
                activity["description"],
                activity_date,
                activity["start_time"],
                activity["end_time"],
                activity["location"],
                activity["status"],
                resident_id,
            ),
        )

        created += 1

    return created


def seed_meals(connection, meals, reference_date):
    """Import the demonstration meal schedule."""
    created = 0

    for meal in meals:
        meal_date = resolve_weekday(
            meal["weekday"], reference_date
        )

        existing = connection.execute(
            """
            SELECT id FROM meals
            WHERE date = ?
              AND meal_type = ?
              AND option_description = ?
            """,
            (
                meal_date,
                meal["meal_type"],
                meal["option_description"],
            ),
        ).fetchone()

        if existing:
            continue

        connection.execute(
            """
            INSERT INTO meals (
                date,
                meal_type,
                option_description,
                status,
                updated_time
            )
            VALUES (
                ?, ?, ?, ?,
                datetime('now')
            )
            """,
            (
                meal_date,
                meal["meal_type"],
                meal["option_description"],
                meal["status"],
            ),
        )

        created += 1

    return created


def main():
    """Initialize and populate the demo database."""

    if Path(DB_PATH).resolve() != (ROOT / "mia_demo.db").resolve():
        raise RuntimeError(
            "Synthetic seeding is allowed only in mia_demo.db."
        )

    residents = load_json("residents.json")
    activities = load_json("activities.json")
    meals = load_json("meals.json")

    reference_date = local_today()

    new_database = not Path(DB_PATH).exists()

    init_db()

    with db() as connection:

        # Remove the original starter records only when
        # initializing a brand-new demonstration database.
        if new_database:
            connection.execute("DELETE FROM activities")
            connection.execute("DELETE FROM meals")

        resident_ids, resident_count = seed_residents(
            connection, residents
        )

        activity_count = seed_activities(
            connection,
            activities,
            resident_ids,
            reference_date,
        )

        meal_count = seed_meals(
            connection,
            meals,
            reference_date,
        )

    print("\nMIA synthetic dataset import completed.")
    print(f"Database: {DB_PATH}")
    print(f"New residents: {resident_count}")
    print(f"New activities: {activity_count}")
    print(f"New meals: {meal_count}")


if __name__ == "__main__":
    main()
