import os
import sqlite3
from contextlib import contextmanager
from datetime import date


DB_PATH = os.getenv("MIA_DB_PATH", "mia.db")


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def db():
    connection = connect()
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def init_db():
    with db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                date TEXT NOT NULL,
                start_time TEXT,
                end_time TEXT,
                location TEXT,
                status TEXT NOT NULL DEFAULT 'draft',
                version INTEGER NOT NULL DEFAULT 1,
                updated_time TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                meal_type TEXT NOT NULL,
                option_description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                version INTEGER NOT NULL DEFAULT 1,
                updated_time TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                staff_id TEXT,
                action TEXT NOT NULL,
                record_changed TEXT NOT NULL,
                timestamp TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS residents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                age INTEGER,
                date_of_birth TEXT,
                room_number TEXT,
                preferred_language TEXT NOT NULL DEFAULT 'de',
                preferred_name TEXT,
                voice_rate REAL NOT NULL DEFAULT 1.0,
                voice_volume INTEGER NOT NULL DEFAULT 70,
                general_notes TEXT,
                emergency_contact TEXT,
                emergency_contact_authorized INTEGER NOT NULL DEFAULT 0
                    CHECK (emergency_contact_authorized IN (0, 1)),
                is_active INTEGER NOT NULL DEFAULT 1,
                created_time TEXT NOT NULL,
                updated_time TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS resident_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                resident_id INTEGER NOT NULL REFERENCES residents(id),
                label TEXT NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_time TEXT NOT NULL,
                last_used_time TEXT
            );
            """
        )
        resident_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(residents)").fetchall()
        }
        if "emergency_contact_authorized" not in resident_columns:
            connection.execute(
                """
                ALTER TABLE residents
                ADD COLUMN emergency_contact_authorized INTEGER NOT NULL DEFAULT 0
                    CHECK (emergency_contact_authorized IN (0, 1))
                """
            )
        activity_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(activities)").fetchall()
        }
        if "resident_id" not in activity_columns:
            connection.execute(
                "ALTER TABLE activities ADD COLUMN resident_id INTEGER REFERENCES residents(id)"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_activities_resident_date "
            "ON activities(resident_id, date, status)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_resident_devices_resident "
            "ON resident_devices(resident_id, is_active)"
        )
        seed_demo_data(connection)


def seed_demo_data(connection: sqlite3.Connection):
    row = connection.execute("SELECT COUNT(*) AS count FROM activities").fetchone()
    if row["count"] > 0:
        return

    today = date.today().isoformat()
    activities = [
        ("Gemeinschaftsfrühstück", "Gemeinsames Frühstück.", today, "08:30", "09:30", "Speisesaal"),
        ("Musikstunde", "Lieder und gemeinsame Musik.", today, "10:00", "11:00", "Gemeinschaftsraum"),
        ("Mittagessen", "Gemeinsames Mittagessen.", today, "12:00", "13:00", "Speisesaal"),
        ("Sitzgymnastik", "Leichte Bewegungsübungen.", today, "15:00", "15:30", "Aktivitätsraum"),
    ]
    for item in activities:
        connection.execute(
            """
            INSERT INTO activities
            (title, description, date, start_time, end_time, location, status, updated_time)
            VALUES (?, ?, ?, ?, ?, ?, 'published', datetime('now'))
            """,
            item,
        )

    meals = [
        ("Mittagessen", "Gemüseauflauf mit Kartoffeln und Salat"),
        ("Abendessen", "Kartoffelsuppe mit Vollkornbrot"),
    ]
    for meal_type, description in meals:
        connection.execute(
            """
            INSERT INTO meals
            (date, meal_type, option_description, status, updated_time)
            VALUES (?, ?, ?, 'published', datetime('now'))
            """,
            (today, meal_type, description),
        )
