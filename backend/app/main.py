import re
import hashlib
import os
import secrets
from datetime import date, time, datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from .db import db, init_db
from .dialogue import recognize_intent, resolve_date, extract_meal_type, extract_period
from .sessions import sessions
from .speech import router as speech_router
from .tts import router as tts_router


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
        if self.date_of_birth and self.date_of_birth > date.today():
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
    if expected and x_admin_key != expected:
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
                   residents.is_active AS resident_is_active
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
            SELECT id, title, description, date, start_time, end_time, location
            FROM activities
            WHERE date = ? AND status = 'published' AND (resident_id IS NULL OR resident_id = ?)
            ORDER BY start_time, id
            """,
            (date, device["resident_id"]),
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
def dialogue_turn(turn: DialogueTurn, x_mia_device_token: str | None = Header(default=None, alias="X-MIA-Device-Token")):
    device = require_resident_device(x_mia_device_token)
    with sessions.lock:
        state = sessions.get(f"{device['device_id']}:{turn.session_id or 'default'}")
        return process_turn(turn, state, x_mia_device_token)


def process_turn(turn, state, x_mia_device_token):
    intent = recognize_intent(turn.text)
    def result(response, status="ok", remember=True):
        if remember:
            state.response = response
        return {"intent": intent, "response_text": response, "status": status}

    if intent == "help":
        return result("Bitte nutzen Sie die Rufklingel oder wenden Sie sich an das Pflegepersonal. Ich kann keine Pflegekraft rufen und keine medizinische Hilfe leisten.")
    if intent == "stop":
        return result("Die Wiedergabe wird gestoppt.", "stop", False)
    if intent == "repeat":
        if state.response:
            return result(state.response, "repeat", False)
        return result("Es gibt noch keine vorherige Antwort zum Wiederholen.", "repeat", False)

    explicit = bool(re.search(r"\b(?:heute|morgen|übermorgen|uebermorgen|gestern|vorgestern)\b|\d{1,2}\.\d{1,2}|\d{4}-\d{2}-\d{2}", turn.text.casefold()))
    continuation = bool(re.match(r"^\s*und\b", turn.text.casefold()))
    next_activity = intent == "follow_up" and not explicit
    if (intent in ("unknown", "follow_up") or (continuation and intent == "activities")) and (explicit or next_activity) and state.intent in ("activities", "meals", "date"):
        intent = state.intent
    try:
        selected_date = resolve_date(turn.text) if explicit or not (continuation or next_activity) else (state.selected_date or date.today())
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
        response = f"{weekday_name(selected_date)}, der {selected_date.strftime('%d.%m.%Y')}."
    elif intent in ("activities", "next_activity"):
        rows = activities(date_text, x_mia_device_token)["activities"]
        upcoming = intent == "next_activity"
        period = extract_period(turn.text)
        if period:
            rows = [r for r in rows if r["start_time"] and period[0] <= r["start_time"] < period[1]]
        if upcoming:
            now = datetime.now()
            rows = [r for r in rows if r["start_time"] and
                    (selected_date > now.date() or
                     (selected_date == now.date() and time.fromisoformat(r["start_time"]) > now.time()))]
            rows = rows[:1]
        if next_activity:
            ids = [row["id"] for row in rows]
            rows = rows[ids.index(state.activity_id)+1:] if state.activity_id in ids else []
            rows = rows[:1]
        if not rows:
            response = "Es gibt keine weitere veröffentlichte Aktivität." if next_activity else f"Für {selected_date.strftime('%d.%m.%Y')} ist kein veröffentlichter Aktivitätsplan verfügbar. Bitte fragen Sie das Pflegepersonal."
            if upcoming or period:
                response = "Für diesen Zeitraum ist keine passende kommende Aktivität eingetragen." if upcoming else "Für diesen Zeitraum ist keine Aktivität eingetragen."
            status = "no_data"
        else:
            activity_id = rows[0]["id"]
            parts = [f"{r['title']}" + (f" um {r['start_time']} Uhr" if r['start_time'] else "") + (f" – {r['location']}" if r['location'] else "") for r in rows]
            response = f"Am {selected_date.strftime('%d.%m.%Y')}: " + "; ".join(parts) + "."
    elif intent == "meals":
        rows = menus(date_text, None, x_mia_device_token)["meals"]
        if meal_type:
            rows = [r for r in rows if r["meal_type"].casefold() == meal_type.casefold()]
        if not rows:
            response = f"Für {selected_date.strftime('%d.%m.%Y')} ist kein passender veröffentlichter Speiseplan verfügbar. Bitte fragen Sie das Pflegepersonal."
            status = "no_data"
        else:
            response = f"Für {weekday_name(selected_date)} stehen auf dem Speiseplan: " + "; ".join(f"{r['meal_type']}: {r['option_description']}" for r in rows) + "."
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
    # Unlike the legacy admin routes, this read endpoint fails closed.
    if not os.getenv("MIA_ADMIN_API_KEY", "").strip():
        raise HTTPException(503, "Administrator-Schlüssel nicht konfiguriert")
    require_admin_key(x_admin_key)
    start = validate_query_date(start_date)
    end = validate_query_date(end_date)
    if not 0 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 6:
        raise HTTPException(422, "Zeitraum muss 1 bis 7 Tage umfassen")
    with db() as connection:
        activities = connection.execute("""
            SELECT a.id, a.title, a.description, a.date, a.start_time,
                   a.end_time, a.location, a.status, a.resident_id,
                   r.full_name AS resident_name
            FROM activities a LEFT JOIN residents r ON r.id = a.resident_id
            WHERE a.date BETWEEN ? AND ?
            ORDER BY a.date, a.start_time, a.id
        """, (start, end)).fetchall()
        meals = connection.execute(f"""
            SELECT id, date, meal_type, option_description, status FROM meals
            WHERE date BETWEEN ? AND ? ORDER BY date, {MEAL_ORDER}
        """, (start, end)).fetchall()
    return {"activities": [dict(row) for row in activities],
            "meals": [dict(row) for row in meals]}


@app.post("/v1/admin/activities")
def create_activity(item: ActivityInput, x_admin_key: str | None = Header(default=None)):
    require_schedule_admin(x_admin_key)
    with db() as connection:
        resident = connection.execute(
            "SELECT id FROM residents WHERE id = ? AND is_active = 1",
            (item.resident_id,),
        ).fetchone()
        if item.resident_id is not None and resident is None:
            raise HTTPException(status_code=404, detail="Aktiver Bewohner nicht gefunden")
        cursor = connection.execute(
            """
            INSERT INTO activities
            (resident_id, title, description, date, start_time, end_time, location, status, updated_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', datetime('now'))
            """,
            (
                item.resident_id,
                item.title,
                item.description,
                item.date,
                item.start_time,
                item.end_time,
                item.location,
            ),
        )
        connection.execute(
            "INSERT INTO audit_records (staff_id, action, record_changed, timestamp) VALUES ('staff', 'create_draft', ?, datetime('now'))",
            (str(cursor.lastrowid),),
        )
    return {"id": cursor.lastrowid, "status": "draft"}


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
            f"UPDATE {table} SET status = 'published', version = version + 1, updated_time = datetime('now') WHERE id = ?",
            (item.id,),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")
        connection.execute(
            "INSERT INTO audit_records (staff_id, action, record_changed, timestamp) VALUES ('staff', 'publish', ?, datetime('now'))",
            (f"{item.kind}:{item.id}",),
        )
    return {"id": item.id, "status": "published"}


def require_schedule_admin(key):
    if not os.getenv("MIA_ADMIN_API_KEY", "").strip():
        raise HTTPException(503, "Administrator-Schlüssel nicht konfiguriert")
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
            cursor = connection.execute("""UPDATE activities SET resident_id=?, title=?, description=?, date=?, start_time=?, end_time=?, location=?, status='draft', version=version+1, updated_time=datetime('now') WHERE id=?""", (item.resident_id,item.title,item.description,item.date,item.start_time,item.end_time,item.location,entry_id))
        else:
            cursor = connection.execute("""UPDATE meals SET date=?, meal_type=?, option_description=?, status='draft', version=version+1, updated_time=datetime('now') WHERE id=?""", (item.date,item.meal_type,item.option_description,entry_id))
        if not cursor.rowcount:
            raise HTTPException(404, "Eintrag nicht gefunden")
        connection.execute("INSERT INTO audit_records (staff_id, action, record_changed, timestamp) VALUES ('staff', ?, ?, datetime('now'))", ('delete' if item is None else 'update_draft', f'{kind}:{entry_id}'))
    return {"id": entry_id, "status": "deleted" if item is None else "draft"}

@app.put("/v1/admin/activities/{entry_id}")
def update_activity(entry_id: int, item: ActivityInput, x_admin_key: str | None = Header(default=None)):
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