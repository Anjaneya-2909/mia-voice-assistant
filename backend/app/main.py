import re
import hashlib
import os
import secrets
import sqlite3
from datetime import date, time, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from .db import db, init_db
from .dialogue import recognize_intent, resolve_date, extract_meal_type, extract_period, has_explicit_date
from .sessions import sessions
from .speech import router as speech_router
from .tts import router as tts_router
from .formatting import format_date_for_speech, format_relative_date
from .clock import local_now, local_today
from .recurrence import Frequency, Priority, occurrence_dates
from .reminders import ReminderMinutes, due_reminder
from .participation import ParticipationStatus, PARTICIPATION_LABELS, has_started, current_participation


ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = ROOT / "frontend" / "resident"
STAFF_DIR = ROOT / "frontend" / "staff"

app = FastAPI(title="MIA Voice Assistant", version="0.1.0")
app.include_router(speech_router)
app.include_router(tts_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")


def validate_date(value: str) -> str:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Date must use YYYY-MM-DD")
    date.fromisoformat(value)
    return value


def validate_query_date(value: str) -> str:
    try:
        return validate_date(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid date; use YYYY-MM-DD") from exc


MEAL_ORDER = """CASE lower(meal_type)
    WHEN 'frühstück' THEN 1 WHEN 'mittagessen' THEN 2
    WHEN 'abendessen' THEN 3 ELSE 4 END, meal_type, id"""


class DialogueTurn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    session_id: str | None = Field(default=None, max_length=100)


class ResidentInput(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    age: int | None = Field(default=None, ge=0, le=130)
    date_of_birth: date | None = None
    room_number: str | None = Field(default=None, max_length=50)
    preferred_language: str = Field(default="de", min_length=2, max_length=35)
    preferred_name: str | None = Field(default=None, max_length=100)
    voice_rate: float = Field(default=1.0, ge=0.5, le=2.0)
    voice_volume: int = Field(default=70, ge=0, le=100)
    general_notes: str | None = Field(default=None, max_length=2000)
    emergency_contact: str | None = Field(default=None, max_length=300)
    emergency_contact_authorized: bool = False

    @field_validator("full_name", "preferred_language", mode="before")
    @classmethod
    def strip_required_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator(
        "room_number",
        "preferred_name",
        "general_notes",
        "emergency_contact",
        mode="before",
    )
    @classmethod
    def strip_optional_text(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value

    @model_validator(mode="after")
    def require_age_or_birth_date(self):
        if self.age is None and self.date_of_birth is None:
            raise ValueError("Age or date of birth is required")
        if self.date_of_birth and self.date_of_birth > local_today():
            raise ValueError("Date of birth cannot be in the future")
        if self.emergency_contact and not self.emergency_contact_authorized:
            raise ValueError("Emergency contact requires authorization")
        return self


class DeviceInput(BaseModel):
    label: str = Field(min_length=1, max_length=100)

    @field_validator("label", mode="before")
    @classmethod
    def strip_label(cls, value):
        return value.strip() if isinstance(value, str) else value


class ActivityInput(BaseModel):
    resident_id: int | None = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    date: str
    start_time: str | None = None
    end_time: str | None = None
    location: str | None = None
    priority: Priority = "normal"
    reminder_minutes: ReminderMinutes | None = None

    @field_validator("reminder_minutes", mode="before")
    @classmethod
    def check_reminder_minutes(cls, value):
        if value is not None and type(value) is not int:
            raise ValueError("Reminder minutes must be an integer")
        return value

    @field_validator("title", mode="before")
    @classmethod
    def strip_title(cls, value):
        return value.strip() if isinstance(value, str) else value


    @field_validator("date")
    @classmethod
    def check_date(cls, value):
        return validate_date(value)

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def check_time(cls, value):
        if value is None or value == "":
            return None
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
            raise ValueError("Time must use HH:MM")
        time.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def check_time_order(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValueError("End time must be after start time")
        if self.reminder_minutes is not None and not self.start_time:
            raise ValueError("Reminder requires a start time")
        return self


class ActivityCreateInput(ActivityInput):
    recurrence: Frequency = "none"
    recurrence_until: str | None = None

    @model_validator(mode="after")
    def check_recurrence(self):
        if self.recurrence_until is not None:
            validate_date(self.recurrence_until)
        occurrence_dates(
            date.fromisoformat(self.date),
            self.recurrence,
            date.fromisoformat(self.recurrence_until) if self.recurrence_until else None,
        )
        return self


class MealInput(BaseModel):
    date: str
    meal_type: str = Field(min_length=1, max_length=100)
    option_description: str = Field(min_length=1, max_length=1000)


    @field_validator("date")
    @classmethod
    def check_date(cls, value):
        return validate_date(value)


class PublishInput(BaseModel):
    kind: Literal["activity", "meal"]
    id: int


def require_admin_key(x_admin_key: str | None):
    expected = os.getenv("MIA_ADMIN_API_KEY", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="Administrator-Schlüssel nicht konfiguriert")
    if not x_admin_key or not secrets.compare_digest(x_admin_key.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Ungültiger Administrator-Schlüssel")


def hash_device_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def require_resident_device(x_mia_device_token: str | None):
    if not x_mia_device_token:
        raise HTTPException(status_code=401, detail="Dieses Gerät ist nicht eingerichtet.")

    with db() as connection:
        row = connection.execute(
            """
            SELECT resident_devices.id AS device_id,
                   residents.id AS resident_id,
                   residents.is_active AS resident_is_active,
                   residents.preferred_name, residents.preferred_language,
                   residents.voice_rate, residents.voice_volume
            FROM resident_devices
            JOIN residents ON residents.id = resident_devices.resident_id
            WHERE resident_devices.token_hash = ?
              AND resident_devices.is_active = 1
            """,
            (hash_device_token(x_mia_device_token),),
        ).fetchone()
        if row is None or not row["resident_is_active"]:
            raise HTTPException(status_code=401, detail="Dieses Gerät ist nicht eingerichtet.")
        connection.execute(
            "UPDATE resident_devices SET last_used_time = datetime('now') WHERE id = ?",
            (row["device_id"],),
        )
        return dict(row)


def resident_payload(row):
    result = dict(row)
    result["is_active"] = bool(result["is_active"])
    result["emergency_contact_authorized"] = bool(
        result["emergency_contact_authorized"]
    )
    return result


def weekday_name(value: date) -> str:
    names = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
    return names[value.weekday()]


def format_activities(rows):
    if not rows:
        return None
    first = rows[0]
    if len(rows) == 1:
        return f"{first['title']} um {first['start_time']} Uhr im {first['location']}."
    parts = [
        f"{row['start_time']} Uhr {row['title']} im {row['location']}"
        for row in rows
    ]
    return "Heute sind geplant: " + "; ".join(parts) + "."


init_db()


@app.on_event("startup")
def startup():
    init_db()


@app.get("/", include_in_schema=False)
def resident_page():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/staff", include_in_schema=False)
def staff_page():
    return FileResponse(STAFF_DIR / "index.html")


@app.get("/v1/health")
def health():
    try:
        with db() as connection:
            connection.execute("SELECT 1").fetchone()
        return {"status": "ok"}
    except Exception:
        return {"status": "error"}


@app.get("/v1/admin/residents")
def list_residents(
    q: str = "",
    include_inactive: bool = False,
    x_admin_key: str | None = Header(default=None),
):
    require_admin_key(x_admin_key)
    sql = """
        SELECT id, full_name, age, date_of_birth, room_number, preferred_language,
               preferred_name, voice_rate, voice_volume, is_active,
               emergency_contact_authorized, created_time, updated_time
        FROM residents
    """
    parameters: list[object] = []
    conditions = []
    if not include_inactive:
        conditions.append("is_active = 1")
    if q.strip():
        conditions.append(
            "(full_name LIKE ? OR preferred_name LIKE ? OR CAST(id AS TEXT) LIKE ?)"
        )
        search = f"%{q.strip()}%"
        parameters.extend((search, search, search))
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY full_name, id"
    with db() as connection:
        rows = connection.execute(sql, parameters).fetchall()
    return {"residents": [resident_payload(row) for row in rows]}


@app.post("/v1/admin/residents")
def create_resident(
    item: ResidentInput,
    x_admin_key: str | None = Header(default=None),
):
    require_admin_key(x_admin_key)
    with db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO residents
            (full_name, age, date_of_birth, room_number, preferred_language,
             preferred_name, voice_rate, voice_volume, general_notes,
             emergency_contact, emergency_contact_authorized, created_time, updated_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
            """,
            (
                item.full_name.strip(),
                item.age,
                item.date_of_birth.isoformat() if item.date_of_birth else None,
                item.room_number,
                item.preferred_language,
                item.preferred_name,
                item.voice_rate,
                item.voice_volume,
                item.general_notes,
                item.emergency_contact,
                int(item.emergency_contact_authorized),
            ),
        )
        resident_id = cursor.lastrowid
        connection.execute(
            """
            INSERT INTO audit_records (staff_id, action, record_changed, timestamp)
            VALUES ('staff', 'create_resident', ?, datetime('now'))
            """,
            (str(resident_id),),
        )
        row = connection.execute(
            "SELECT * FROM residents WHERE id = ?",
            (resident_id,),
        ).fetchone()
    return resident_payload(row)


@app.get("/v1/admin/residents/{resident_id}")
def get_resident(
    resident_id: int,
    x_admin_key: str | None = Header(default=None),
):
    require_admin_key(x_admin_key)
    with db() as connection:
        row = connection.execute(
            "SELECT * FROM residents WHERE id = ?",
            (resident_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Bewohner nicht gefunden")
    return resident_payload(row)


@app.put("/v1/admin/residents/{resident_id}")
def update_resident(
    resident_id: int,
    item: ResidentInput,
    x_admin_key: str | None = Header(default=None),
):
    require_admin_key(x_admin_key)
    with db() as connection:
        cursor = connection.execute(
            """
            UPDATE residents
            SET full_name = ?, age = ?, date_of_birth = ?, room_number = ?,
                preferred_language = ?, preferred_name = ?, voice_rate = ?,
                voice_volume = ?, general_notes = ?, emergency_contact = ?,
                emergency_contact_authorized = ?, updated_time = datetime('now')
            WHERE id = ?
            """,
            (
                item.full_name.strip(),
                item.age,
                item.date_of_birth.isoformat() if item.date_of_birth else None,
                item.room_number,
                item.preferred_language,
                item.preferred_name,
                item.voice_rate,
                item.voice_volume,
                item.general_notes,
                item.emergency_contact,
                int(item.emergency_contact_authorized),
                resident_id,
            ),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Bewohner nicht gefunden")
        connection.execute(
            """
            INSERT INTO audit_records (staff_id, action, record_changed, timestamp)
            VALUES ('staff', 'update_resident', ?, datetime('now'))
            """,
            (str(resident_id),),
        )
        row = connection.execute(
            "SELECT * FROM residents WHERE id = ?",
            (resident_id,),
        ).fetchone()
    return resident_payload(row)


@app.post("/v1/admin/residents/{resident_id}/deactivate")
def deactivate_resident(
    resident_id: int,
    x_admin_key: str | None = Header(default=None),
):
    require_admin_key(x_admin_key)
    with db() as connection:
        cursor = connection.execute(
            """
            UPDATE residents
            SET is_active = 0, updated_time = datetime('now')
            WHERE id = ? AND is_active = 1
            """,
            (resident_id,),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Aktiver Bewohner nicht gefunden")
        connection.execute(
            "UPDATE resident_devices SET is_active = 0 WHERE resident_id = ?",
            (resident_id,),
        )
        connection.execute(
            """
            INSERT INTO audit_records (staff_id, action, record_changed, timestamp)
            VALUES ('staff', 'deactivate_resident', ?, datetime('now'))
            """,
            (str(resident_id),),
        )
    return {"id": resident_id, "status": "inactive"}


@app.post("/v1/admin/residents/{resident_id}/devices")
def assign_device(
    resident_id: int,
    item: DeviceInput,
    x_admin_key: str | None = Header(default=None),
):
    require_admin_key(x_admin_key)
    token = secrets.token_urlsafe(32)
    with db() as connection:
        resident = connection.execute(
            "SELECT id FROM residents WHERE id = ? AND is_active = 1",
            (resident_id,),
        ).fetchone()
        if resident is None:
            raise HTTPException(status_code=404, detail="Aktiver Bewohner nicht gefunden")
        cursor = connection.execute(
            """
            INSERT INTO resident_devices
            (resident_id, label, token_hash, created_time)
            VALUES (?, ?, ?, datetime('now'))
            """,
            (resident_id, item.label.strip(), hash_device_token(token)),
        )
        device_id = cursor.lastrowid
        connection.execute(
            """
            INSERT INTO audit_records (staff_id, action, record_changed, timestamp)
            VALUES ('staff', 'assign_device', ?, datetime('now'))
            """,
            (str(device_id),),
        )
    return {
        "device_id": device_id,
        "resident_id": resident_id,
        "label": item.label.strip(),
        "device_token": token,
        "message": "Copy this token to the assigned resident device. It is shown only once.",
    }


@app.delete("/v1/admin/devices/{device_id}")
def revoke_device(
    device_id: int,
    x_admin_key: str | None = Header(default=None),
):
    require_admin_key(x_admin_key)
    with db() as connection:
        cursor = connection.execute(
            "UPDATE resident_devices SET is_active = 0 WHERE id = ? AND is_active = 1",
            (device_id,),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Aktives Gerät nicht gefunden")
        connection.execute(
            """
            INSERT INTO audit_records (staff_id, action, record_changed, timestamp)
            VALUES ('staff', 'revoke_device', ?, datetime('now'))
            """,
            (str(device_id),),
        )
    return {"device_id": device_id, "status": "revoked"}


def device_preferences_payload(device):
    """Expose only the approved preferences from the authenticated resident."""
    requested = device["preferred_language"]
    german = requested.lower().replace("_", "-").split("-")[0] == "de"
    return {
        "preferred_name": device["preferred_name"], "preferred_language": requested,
        "voice_rate": device["voice_rate"], "voice_volume": device["voice_volume"],
        "effective_language": "de", "language_supported": german,
    }


@app.get("/v1/device")
def device_preferences(response: Response, x_mia_device_token: str | None = Header(default=None, alias="X-MIA-Device-Token")):
    response.headers["Cache-Control"] = "no-store"
    return device_preferences_payload(require_resident_device(x_mia_device_token))


class ReminderAcknowledgement(BaseModel):
    version: int = Field(ge=1)


@app.get("/v1/reminders")
def reminders(response: Response, x_mia_device_token: str | None = Header(default=None, alias="X-MIA-Device-Token")):
    device = require_resident_device(x_mia_device_token)
    response.headers["Cache-Control"] = "no-store"
    now = local_now()
    # Tomorrow's early activity may be due before midnight; yesterday's late one
    # may remain due briefly after midnight.
    with db() as connection:
        rows = connection.execute("""
            SELECT a.id, a.title, a.date, a.start_time, a.location,
                   a.priority, a.version, a.reminder_minutes
            FROM activities a
            WHERE a.date BETWEEN ? AND ? AND a.status='published'
            AND a.reminder_minutes IS NOT NULL AND a.start_time IS NOT NULL
            AND (a.resident_id IS NULL OR a.resident_id=?)
            AND NOT EXISTS (
                SELECT 1 FROM reminder_acknowledgements ack
                WHERE ack.device_id=? AND ack.activity_id=a.id AND ack.activity_version=a.version
            )
            AND NOT EXISTS (
                SELECT 1 FROM activity_participation p
                WHERE p.activity_id=a.id AND p.activity_version=a.version
                  AND p.resident_id=? AND p.status!='scheduled'
            )
            ORDER BY a.date, a.start_time,
                     CASE a.priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, a.id
        """, ((now.date()-timedelta(days=1)).isoformat(), (now.date()+timedelta(days=1)).isoformat(),
              device["resident_id"], device["device_id"], device["resident_id"])).fetchall()
    return {"reminders": [item for row in rows if (item := due_reminder(row, now)) is not None],
            "preferences": device_preferences_payload(device)}


@app.post("/v1/reminders/{activity_id}/acknowledge")
def acknowledge_reminder(activity_id: int, item: ReminderAcknowledgement,
                         x_mia_device_token: str | None = Header(default=None, alias="X-MIA-Device-Token")):
    device = require_resident_device(x_mia_device_token)
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("""
            SELECT id,title,date,start_time,location,priority,version,reminder_minutes
            FROM activities WHERE id=? AND status='published'
            AND (resident_id IS NULL OR resident_id=?)
        """, (activity_id, device["resident_id"])).fetchone()
        if row is None:
            raise HTTPException(404, "Erinnerung nicht gefunden.")
        if row["version"] != item.version:
            raise HTTPException(409, "Die Aktivität wurde geändert. Bitte aktualisieren.")
        if connection.execute("""
            SELECT 1 FROM reminder_acknowledgements
            WHERE device_id=? AND activity_id=? AND activity_version=?
        """, (device["device_id"], activity_id, item.version)).fetchone():
            return {"status": "acknowledged"}
        if current_participation(connection, row, device["resident_id"])["status"] != "scheduled" or due_reminder(row, local_now()) is None:
            raise HTTPException(409, "Diese Erinnerung ist nicht mehr oder noch nicht fällig.")
        connection.execute("""
            INSERT INTO reminder_acknowledgements(device_id,activity_id,activity_version,acknowledged_time)
            VALUES(?,?,?,datetime('now'))
        """, (device["device_id"], activity_id, item.version))
    return {"status": "acknowledged"}


@app.get("/v1/activities")
def activities(
    date: str,
    x_mia_device_token: str | None = Header(default=None, alias="X-MIA-Device-Token"),
):
    device = require_resident_device(x_mia_device_token)
    date = validate_query_date(date)
    with db() as connection:
        rows = connection.execute(
            """
            SELECT a.id, a.title, a.description, a.date, a.start_time, a.end_time, a.location, a.priority,
                   COALESCE(p.status, 'scheduled') AS participation_status
            FROM activities a LEFT JOIN activity_participation p
              ON p.activity_id=a.id AND p.activity_version=a.version AND p.resident_id=?
            WHERE a.date = ? AND a.status = 'published' AND (a.resident_id IS NULL OR a.resident_id = ?)
            ORDER BY a.start_time IS NULL OR a.start_time = '', a.start_time,
                     CASE a.priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, a.id
            """,
            (device["resident_id"], date, device["resident_id"]),
        ).fetchall()
    return {"date": date, "activities": [dict(row) for row in rows]}


@app.get("/v1/menus")
def menus(
    date: str,
    meal_type: str | None = None,
    x_mia_device_token: str | None = Header(default=None, alias="X-MIA-Device-Token"),
):
    require_resident_device(x_mia_device_token)
    date = validate_query_date(date)
    with db() as connection:
        rows = connection.execute(
            f"""
            SELECT id, date, meal_type, option_description
            FROM meals
            WHERE date = ? AND status = 'published'
              AND (? IS NULL OR lower(meal_type) = lower(?))
            ORDER BY {MEAL_ORDER}
            """,
            (date, meal_type, meal_type),
        ).fetchall()
    return {"date": date, "meals": [dict(row) for row in rows]}


@app.post("/v1/dialogue/turn")
def dialogue_turn(turn: DialogueTurn, response: Response, x_mia_device_token: str | None = Header(default=None, alias="X-MIA-Device-Token")):
    device = require_resident_device(x_mia_device_token)
    response.headers["Cache-Control"] = "no-store"
    with sessions.lock:
        state = sessions.get(f"{device['device_id']}:{turn.session_id or 'default'}")
        return process_turn(turn, state, x_mia_device_token, device_preferences_payload(device))


def process_turn(turn, state, x_mia_device_token, preferences):
    now = local_now()
    intent = recognize_intent(turn.text)
    preferred_name = preferences["preferred_name"]
    def result(response, status="ok", remember=True):
        if preferred_name and intent in ("activities", "next_activity", "meals", "date") and status == "ok":
            response = f"Gerne, {preferred_name}. {response}"
        if remember:
            state.response = response
        return {"intent": intent, "response_text": response, "status": status, "preferences": preferences}

    if intent == "greeting":
        greeting = f"Hallo, {preferred_name}." if preferred_name else "Hallo."
        return result(greeting + " Fragen Sie mich gerne nach Ihrem Tagesplan, dem Essen oder dem Datum.")

    if intent == "help":
        return result("Bitte nutzen Sie die Rufklingel oder wenden Sie sich an das Pflegepersonal. Ich kann keine Pflegekraft rufen und keine medizinische Hilfe leisten.")
    if intent == "stop":
        return result("Die Wiedergabe wird gestoppt.", "stop", False)
    if intent == "repeat":
        if state.response:
            return result(state.response, "repeat", False)
        return result("Es gibt noch keine vorherige Antwort zum Wiederholen.", "repeat", False)

    explicit = has_explicit_date(turn.text)
    continuation = bool(re.match(r"^\s*und\b", turn.text.casefold()))
    next_activity = intent == "follow_up" and not explicit
    if (intent in ("unknown", "follow_up") or (continuation and intent == "activities")) and (explicit or next_activity) and state.intent in ("activities", "meals", "date"):
        intent = state.intent
    try:
        selected_date = resolve_date(turn.text, now.date()) if explicit or not (continuation or next_activity) else (state.selected_date or now.date())
    except ValueError:
        return result("Bitte nennen Sie ein gültiges Datum.", "clarification", False)
    date_text = selected_date.isoformat()
    if next_activity and (intent != "activities" or state.activity_id is None):
        return result("Bitte fragen Sie zuerst nach einer Aktivität.", "clarification", False)
    meal_type = extract_meal_type(turn.text)
    if intent == "meals" and not meal_type and (continuation or explicit and recognize_intent(turn.text) == "unknown") and state.intent == "meals":
        meal_type = state.meal_type
    status = "ok"
    activity_id = None
    if intent == "date":
        response = f"{weekday_name(selected_date)}, der {format_date_for_speech(selected_date, ending='')} {selected_date.year}."
    elif intent in ("activities", "next_activity"):
        rows = activities(date_text, x_mia_device_token)["activities"]
        upcoming = intent == "next_activity"
        period = extract_period(turn.text)
        if period:
            rows = [r for r in rows if r["start_time"] and period[0] <= r["start_time"] < period[1]]
        if upcoming:
            current_minute = now.strftime("%H:%M")
            rows = [r for r in rows if r["participation_status"] == "scheduled" and r["start_time"] and
                    (selected_date > now.date() or
                     (selected_date == now.date() and r["start_time"] >= current_minute))]
            if not rows and not explicit and not period:
                # A general next-activity question can refer to a future day.
                device = require_resident_device(x_mia_device_token)
                with db() as connection:
                    future = connection.execute(
                        """SELECT a.id, a.title, a.description, a.date, a.start_time, a.end_time, a.location, a.priority,
                        COALESCE(p.status,'scheduled') AS participation_status
                        FROM activities a LEFT JOIN activity_participation p
                        ON p.activity_id=a.id AND p.activity_version=a.version AND p.resident_id=?
                        WHERE a.date > ? AND a.status = 'published'
                        AND a.start_time IS NOT NULL AND a.start_time != ''
                        AND (a.resident_id IS NULL OR a.resident_id = ?)
                        AND COALESCE(p.status,'scheduled')='scheduled'
                        ORDER BY a.date, a.start_time, CASE a.priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, a.id LIMIT 1""",
                        (device["resident_id"], now.date().isoformat(), device["resident_id"]),
                    ).fetchone()
                if future:
                    rows = [dict(future)]
                    selected_date = date.fromisoformat(future["date"])
            rows = rows[:1]
        if next_activity:
            ids = [row["id"] for row in rows]
            rows = rows[ids.index(state.activity_id)+1:] if state.activity_id in ids else []
            rows = [r for r in rows if r["participation_status"] == "scheduled"][:1]
        if not rows:
            response = "Es gibt keine weitere veröffentlichte Aktivität." if next_activity else f"{format_relative_date(selected_date, now.date())} ist kein veröffentlichter Aktivitätsplan verfügbar. Bitte fragen Sie das Pflegepersonal."
            if upcoming or period:
                response = "Für diesen Zeitraum ist keine passende kommende Aktivität eingetragen." if upcoming else "Für diesen Zeitraum ist keine Aktivität eingetragen."
            status = "no_data"
        else:
            activity_id = rows[0]["id"]
            parts = [("Wichtig: " if r["priority"] == "high" else "") + r["title"] + (f" um {r['start_time']} Uhr" if r['start_time'] else "") + (f" – {r['location']}" if r['location'] else "") + (f" ({PARTICIPATION_LABELS[r['participation_status']]})" if r["participation_status"] != "scheduled" else "") for r in rows]
            response = (
    f"{format_relative_date(selected_date, now.date())}: "
    + "; ".join(parts) + "."
)
    elif intent == "meals":
        rows = menus(date_text, None, x_mia_device_token)["meals"]
        if meal_type:
            rows = [r for r in rows if r["meal_type"].casefold() == meal_type.casefold()]
        if not rows:
            response = f"{format_relative_date(selected_date, now.date())} ist kein passender veröffentlichter Speiseplan verfügbar. Bitte fragen Sie das Pflegepersonal."
            status = "no_data"
        else:
            response = (
    f"{format_relative_date(selected_date, now.date())} "
    "steht Folgendes auf dem Speiseplan: "
    + "; ".join(
        f"{r['meal_type']}: {r['option_description']}"
        for r in rows
    ) + "."
)
    else:
        return result("Das habe ich nicht verstanden. Bitte fragen Sie nach Aktivitäten, Mahlzeiten oder dem Datum.", "clarification", False)
    state.intent = "activities" if intent == "next_activity" else intent
    state.selected_date = selected_date
    state.meal_type = meal_type
    state.activity_id = activity_id if activity_id is not None else (state.activity_id if next_activity else None)
    return result(response, status)


@app.get("/v1/admin/schedule")
def admin_schedule(start_date: str, end_date: str,
                   x_admin_key: str | None = Header(default=None)):
    require_admin_key(x_admin_key)
    start = validate_query_date(start_date)
    end = validate_query_date(end_date)
    if not 0 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 6:
        raise HTTPException(422, "Zeitraum muss 1 bis 7 Tage umfassen")
    with db() as connection:
        activities = connection.execute("""
            SELECT a.id, a.title, a.description, a.date, a.start_time,
                   a.end_time, a.location, a.status, a.resident_id,
                   a.priority, a.series_id, a.series_frequency, a.series_until, a.reminder_minutes,
                   r.full_name AS resident_name,
                   (SELECT COUNT(*) FROM activity_participation p
                    WHERE p.activity_id=a.id AND p.activity_version=a.version AND p.status!='scheduled') AS participation_count,
                   CASE WHEN a.resident_id IS NOT NULL THEN COALESCE(
                     (SELECT p.status FROM activity_participation p WHERE p.activity_id=a.id
                      AND p.activity_version=a.version AND p.resident_id=a.resident_id),'scheduled') END AS participation_status
            FROM activities a LEFT JOIN residents r ON r.id = a.resident_id
            WHERE a.date BETWEEN ? AND ?
            ORDER BY a.date, a.start_time IS NULL OR a.start_time = '', a.start_time,
                     CASE a.priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, a.id
        """, (start, end)).fetchall()
        meals = connection.execute(f"""
            SELECT id, date, meal_type, option_description, status FROM meals
            WHERE date BETWEEN ? AND ? ORDER BY date, {MEAL_ORDER}
        """, (start, end)).fetchall()
    return {"activities": [dict(row) for row in activities],
            "meals": [dict(row) for row in meals]}


class ParticipationInput(BaseModel):
    status: ParticipationStatus
    activity_version: int = Field(ge=1)
    expected_revision: int = Field(ge=0)


def published_activity(connection, activity_id):
    activity = connection.execute(
        "SELECT * FROM activities WHERE id=? AND status='published'", (activity_id,)
    ).fetchone()
    if activity is None:
        raise HTTPException(404, "Veröffentlichte Aktivität nicht gefunden.")
    return activity


@app.get("/v1/admin/activities/{activity_id}/participation")
def get_participation(activity_id: int, response: Response,
                      x_admin_key: str | None = Header(default=None)):
    require_admin_key(x_admin_key)
    response.headers["Cache-Control"] = "no-store"
    with db() as connection:
        connection.execute("BEGIN")
        activity = published_activity(connection, activity_id)
        rows = connection.execute("""
            SELECT r.id AS resident_id, r.full_name, r.room_number,
                   COALESCE(p.status,'scheduled') AS status,
                   COALESCE(p.revision,0) AS revision, p.updated_time
            FROM residents r LEFT JOIN activity_participation p
              ON p.resident_id=r.id AND p.activity_id=? AND p.activity_version=?
            WHERE r.is_active=1 AND (? IS NULL OR r.id=?)
            ORDER BY r.full_name, r.id
        """, (activity_id, activity["version"], activity["resident_id"], activity["resident_id"])).fetchall()
        return {
            "activity": {k: activity[k] for k in ("id","version","title","date","start_time","location")},
            "has_started": has_started(activity, local_now()),
            "residents": [dict(row) for row in rows],
        }


@app.put("/v1/admin/activities/{activity_id}/participation/{resident_id}")
def update_participation(activity_id: int, resident_id: int, item: ParticipationInput,
                         x_admin_key: str | None = Header(default=None)):
    require_admin_key(x_admin_key)
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        activity = published_activity(connection, activity_id)
        if activity["version"] != item.activity_version:
            raise HTTPException(409, "Die Aktivität wurde geändert. Bitte neu laden.")
        if activity["resident_id"] not in (None, resident_id) or not connection.execute(
            "SELECT id FROM residents WHERE id=? AND is_active=1", (resident_id,)
        ).fetchone():
            raise HTTPException(404, "Aktiver zugeordneter Bewohner nicht gefunden.")
        old = current_participation(connection, activity, resident_id)
        if old["revision"] != item.expected_revision:
            raise HTTPException(409, "Der Teilnahmestatus wurde geändert. Bitte neu laden.")
        if old["status"] == item.status:
            return old
        if item.status not in ("scheduled", "cancelled") and not has_started(activity, local_now()):
            raise HTTPException(422, "Teilnahme kann erst ab Beginn des Termins erfasst werden.")
        revision = old["revision"] + 1
        connection.execute("""
            INSERT INTO activity_participation(activity_id,activity_version,resident_id,status,revision,updated_time)
            VALUES(?,?,?,?,?,datetime('now'))
            ON CONFLICT(activity_id,activity_version,resident_id) DO UPDATE SET
                status=excluded.status,revision=excluded.revision,updated_time=excluded.updated_time
        """, (activity_id,item.activity_version,resident_id,item.status,revision))
        connection.execute("""
            INSERT INTO activity_participation_history(
                activity_id,activity_version,resident_id,title,activity_date,start_time,location,
                previous_status,status,revision,changed_time,staff_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,datetime('now'),'staff')
        """, (activity_id,item.activity_version,resident_id,activity["title"],activity["date"],
              activity["start_time"],activity["location"],old["status"],item.status,revision))
        return current_participation(connection, activity, resident_id)


@app.get("/v1/admin/participation-history")
def participation_history(start_date: str, end_date: str, response: Response,
                          resident_id: int | None = None, status: ParticipationStatus | None = None,
                          limit: int = 50, offset: int = 0,
                          x_admin_key: str | None = Header(default=None)):
    require_admin_key(x_admin_key)
    response.headers["Cache-Control"] = "no-store"
    start, end = validate_query_date(start_date), validate_query_date(end_date)
    if not 0 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 365:
        raise HTTPException(422, "Zeitraum muss 1 bis 366 Tage umfassen.")
    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(422, "Ungültige Seitengröße.")
    with db() as connection:
        connection.execute("BEGIN")
        where = " WHERE h.activity_date BETWEEN ? AND ? AND (? IS NULL OR h.resident_id=?) AND (? IS NULL OR h.status=?)"
        args = (start,end,resident_id,resident_id,status,status)
        total = connection.execute("SELECT COUNT(*) FROM activity_participation_history h"+where,args).fetchone()[0]
        rows = connection.execute("""
            SELECT h.*, r.full_name AS resident_name,
                   CASE WHEN a.id IS NULL THEN 'deleted'
                        WHEN a.version != h.activity_version THEN 'previous_version'
                        ELSE 'current' END AS activity_state
            FROM activity_participation_history h JOIN residents r ON r.id=h.resident_id
            LEFT JOIN activities a ON a.id=h.activity_id
        """+where+" ORDER BY h.id DESC LIMIT ? OFFSET ?", (*args,limit,offset)).fetchall()
    return {"history": [dict(row) for row in rows], "total": total, "limit": limit, "offset": offset}


@app.post("/v1/admin/activities")
def create_activity(item: ActivityCreateInput, x_admin_key: str | None = Header(default=None)):
    require_schedule_admin(x_admin_key)
    days = occurrence_dates(
        date.fromisoformat(item.date), item.recurrence,
        date.fromisoformat(item.recurrence_until) if item.recurrence_until else None,
    )
    series_id = secrets.token_hex(16) if item.recurrence != "none" else None
    ids = []
    with db() as connection:
        if item.resident_id is not None and not connection.execute(
            "SELECT id FROM residents WHERE id = ? AND is_active = 1", (item.resident_id,)
        ).fetchone():
            raise HTTPException(404, "Aktiver Bewohner nicht gefunden")
        for day in days:
            cursor = connection.execute(
                """INSERT INTO activities
                (resident_id,title,description,date,start_time,end_time,location,priority,
                 series_id,series_frequency,series_until,reminder_minutes,status,updated_time)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'draft',datetime('now'))""",
                (item.resident_id,item.title,item.description,day.isoformat(),item.start_time,
                 item.end_time,item.location,item.priority,series_id,
                 item.recurrence if series_id else None,item.recurrence_until,item.reminder_minutes),
            )
            ids.append(cursor.lastrowid)
            connection.execute(
                "INSERT INTO audit_records (staff_id,action,record_changed,timestamp) VALUES ('staff','create_draft',?,datetime('now'))",
                (f"activity:{cursor.lastrowid}",),
            )
    return {"id": ids[0], "status": "draft", "created_count": len(ids),
            "series_id": series_id, "first_date": days[0].isoformat(), "last_date": days[-1].isoformat()}


@app.post("/v1/admin/activity-series/{series_id}/publish")
def publish_activity_series(series_id: str, x_admin_key: str | None = Header(default=None)):
    """Publish remaining drafts only; do not touch already published occurrences."""
    require_schedule_admin(x_admin_key)
    with db() as connection:
        if not connection.execute("SELECT id FROM activities WHERE series_id=? LIMIT 1", (series_id,)).fetchone():
            raise HTTPException(404, "Serie nicht gefunden")
        cursor = connection.execute(
            """UPDATE activities SET status='published',version=version+1,updated_time=datetime('now')
               WHERE series_id=? AND status='draft'""", (series_id,)
        )
        count = cursor.rowcount
        if count:
            connection.execute(
                "INSERT INTO audit_records (staff_id,action,record_changed,timestamp) VALUES ('staff','publish_series',?,datetime('now'))",
                (f"series:{series_id}:{count}",),
            )
    return {"series_id": series_id, "published_count": count}


@app.delete("/v1/admin/activity-series/{series_id}")
def cancel_activity_series(series_id: str, from_date: str, x_admin_key: str | None = Header(default=None)):
    """Cancel this series from a chosen current/future date, preserving previous occurrences."""
    require_schedule_admin(x_admin_key)
    validate_query_date(from_date)
    if date.fromisoformat(from_date) < local_today():
        raise HTTPException(422, "Eine Serie kann nur ab heute beendet werden.")
    with db() as connection:
        if not connection.execute("SELECT id FROM activities WHERE series_id=? LIMIT 1", (series_id,)).fetchone():
            raise HTTPException(404, "Serie nicht gefunden")
        cursor = connection.execute("DELETE FROM activities WHERE series_id=? AND date>=?", (series_id,from_date))
        count = cursor.rowcount
        if count:
            connection.execute(
                "INSERT INTO audit_records (staff_id,action,record_changed,timestamp) VALUES ('staff','cancel_series',?,datetime('now'))",
                (f"series:{series_id}:{from_date}:{count}",),
            )
    return {"series_id": series_id, "deleted_count": count}


@app.post("/v1/admin/menus")
def create_meal(item: MealInput, x_admin_key: str | None = Header(default=None)):
    require_schedule_admin(x_admin_key)
    with db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO meals
            (date, meal_type, option_description, status, updated_time)
            VALUES (?, ?, ?, 'draft', datetime('now'))
            """,
            (item.date, item.meal_type, item.option_description),
        )
        connection.execute(
            "INSERT INTO audit_records (staff_id, action, record_changed, timestamp) VALUES ('staff', 'create_draft', ?, datetime('now'))",
            (str(cursor.lastrowid),),
        )
    return {"id": cursor.lastrowid, "status": "draft"}


@app.post("/v1/admin/publish")
def publish(item: PublishInput, x_admin_key: str | None = Header(default=None)):
    require_schedule_admin(x_admin_key)
    table = "activities" if item.kind == "activity" else "meals"
    with db() as connection:
        cursor = connection.execute(
            f"UPDATE {table} SET status = 'published', version = version + 1, updated_time = datetime('now') WHERE id = ? AND status != 'published'",
            (item.id,),
        )
        if cursor.rowcount == 0:
            if not connection.execute(f"SELECT id FROM {table} WHERE id=?", (item.id,)).fetchone():
                raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")
            return {"id": item.id, "status": "published"}
        connection.execute(
            "INSERT INTO audit_records (staff_id, action, record_changed, timestamp) VALUES ('staff', 'publish', ?, datetime('now'))",
            (f"{item.kind}:{item.id}",),
        )
    return {"id": item.id, "status": "published"}


def require_schedule_admin(key):
    require_admin_key(key)


def change_schedule(kind, entry_id, key, item=None):
    require_schedule_admin(key)
    table = "activities" if kind == "activity" else "meals"
    with db() as connection:
        if item is None:
            cursor = connection.execute(f"DELETE FROM {table} WHERE id = ?", (entry_id,))
        elif kind == "activity":
            if item.resident_id is not None and not connection.execute(
                "SELECT id FROM residents WHERE id = ? AND is_active = 1", (item.resident_id,)
            ).fetchone():
                raise HTTPException(404, "Aktiver Bewohner nicht gefunden")
            try:
                cursor = connection.execute(
                    """UPDATE activities SET resident_id=?,title=?,description=?,date=?,start_time=?,end_time=?,location=?,
                       priority=COALESCE(?,priority),
                       reminder_minutes=CASE WHEN ? IS NULL THEN NULL WHEN ? THEN ? ELSE reminder_minutes END,
                       status='draft',version=version+1,updated_time=datetime('now') WHERE id=?""",
                    (item.resident_id,item.title,item.description,item.date,item.start_time,item.end_time,item.location,
                     item.priority if "priority" in item.model_fields_set else None,
                     item.start_time, "reminder_minutes" in item.model_fields_set, item.reminder_minutes, entry_id),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "An diesem Tag gibt es bereits einen Termin dieser Serie.") from exc
        else:
            cursor = connection.execute("""UPDATE meals SET date=?, meal_type=?, option_description=?, status='draft', version=version+1, updated_time=datetime('now') WHERE id=?""", (item.date,item.meal_type,item.option_description,entry_id))
        if not cursor.rowcount:
            raise HTTPException(404, "Eintrag nicht gefunden")
        connection.execute("INSERT INTO audit_records (staff_id, action, record_changed, timestamp) VALUES ('staff', ?, ?, datetime('now'))", ('delete' if item is None else 'update_draft', f'{kind}:{entry_id}'))
    return {"id": entry_id, "status": "deleted" if item is None else "draft"}

@app.put("/v1/admin/activities/{entry_id}")
def update_activity(entry_id: int, item: ActivityCreateInput, x_admin_key: str | None = Header(default=None)):
    require_schedule_admin(x_admin_key)
    if item.recurrence != "none":
        raise HTTPException(422, "Bestehende Termine können nur einzeln bearbeitet werden.")
    return change_schedule("activity", entry_id, x_admin_key, item)

@app.put("/v1/admin/menus/{entry_id}")
def update_meal(entry_id: int, item: MealInput, x_admin_key: str | None = Header(default=None)):
    return change_schedule("meal", entry_id, x_admin_key, item)

@app.delete("/v1/admin/activities/{entry_id}")
def delete_activity(entry_id: int, x_admin_key: str | None = Header(default=None)):
    return change_schedule("activity", entry_id, x_admin_key)

@app.delete("/v1/admin/menus/{entry_id}")
def delete_meal(entry_id: int, x_admin_key: str | None = Header(default=None)):
    return change_schedule("meal", entry_id, x_admin_key)