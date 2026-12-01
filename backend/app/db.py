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
            """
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
