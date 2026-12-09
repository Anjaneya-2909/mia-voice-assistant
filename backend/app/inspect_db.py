
"""Inspect the MIA demonstration database."""

from .db import db, DB_PATH


def main():
    print(f"\nDatabase: {DB_PATH}")

    with db() as connection:

        print("\n--- TABLE COUNTS ---")

        tables = [
            "residents",
            "activities",
            "meals",
            "resident_devices",
            "audit_records",
        ]

        for table in tables:
            count = connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            print(f"{table}: {count}")

        print("\n--- RESIDENT PROFILES ---")

        residents = connection.execute(
            """
            SELECT id, full_name, age, room_number,
                   preferred_name, voice_rate, voice_volume
            FROM residents
            ORDER BY id
            """
        ).fetchall()

        for resident in residents:
            print(dict(resident))

        print("\n--- SHARED ACTIVITIES ---")

        shared = connection.execute(
            """
            SELECT COUNT(*) FROM activities
            WHERE resident_id IS NULL
            """
        ).fetchone()[0]

        print(f"Shared activities: {shared}")

        print("\n--- RESIDENT-SPECIFIC ACTIVITIES ---")

        activities = connection.execute(
            """
            SELECT r.full_name, a.title, a.date,
                   a.start_time, a.status
            FROM activities a
            JOIN residents r ON a.resident_id = r.id
            ORDER BY r.id, a.date, a.start_time
            """
        ).fetchall()

        for activity in activities:
            print(dict(activity))

        print("\n--- WEEKLY SCHEDULE ---")

        schedule = connection.execute(
            """
            SELECT date, COUNT(*) AS activity_count
            FROM activities
            GROUP BY date
            ORDER BY date
            """
        ).fetchall()

        for day in schedule:
            print(dict(day))

        print("\n--- DATABASE INTEGRITY ---")

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print(f"Integrity: {integrity}")
        print(f"Foreign key violations: {len(violations)}")


if __name__ == "__main__":
    main()
