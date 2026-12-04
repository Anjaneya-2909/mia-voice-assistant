import os
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .db import db, init_db
from .dialogue import recognize_intent, resolve_date

from .session import session_manager     #rr


ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = ROOT / "frontend" / "resident"
STAFF_DIR = ROOT / "frontend" / "staff"

app = FastAPI(title="MIA Voice Assistant", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")


class DialogueTurn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    session_id: str | None = Field(default=None, max_length=100)


class ActivityInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    date: str
    start_time: str | None = None
    end_time: str | None = None
    location: str | None = None


class MealInput(BaseModel):
    date: str
    meal_type: str = Field(min_length=1, max_length=100)
    option_description: str = Field(min_length=1, max_length=1000)


class PublishInput(BaseModel):
    kind: Literal["activity", "meal"]
    id: int


def require_admin_key(x_admin_key: str | None):
    expected = os.getenv("MIA_ADMIN_API_KEY", "").strip()
    if expected and x_admin_key != expected:
        raise HTTPException(status_code=401, detail="Ungültiger Administrator-Schlüssel")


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


@app.get("/v1/activities")
def activities(date: str):
    with db() as connection:
        rows = connection.execute(
            """
            SELECT id, title, description, date, start_time, end_time, location
            FROM activities
            WHERE date = ? AND status = 'published'
            ORDER BY start_time, id
            """,
            (date,),
        ).fetchall()
    return {"date": date, "activities": [dict(row) for row in rows]}


@app.get("/v1/menus")
def menus(date: str):
    with db() as connection:
        rows = connection.execute(
            """
            SELECT id, date, meal_type, option_description
            FROM meals
            WHERE date = ? AND status = 'published'
            ORDER BY meal_type, id
            """,
            (date,),
        ).fetchall()
    return {"date": date, "meals": [dict(row) for row in rows]}


@app.post("/v1/dialogue/turn")
def dialogue_turn(turn: DialogueTurn):
    session_id = turn.session_id or "default"       #rr
    intent = recognize_intent(turn.text)
    selected_date = resolve_date(turn.text)
    date_text = selected_date.isoformat()
    status = "ok"

    
    if intent == "help":
        response = "Bitte nutzen Sie die Rufklingel oder wenden Sie sich an das Pflegepersonal. MIA kann keine medizinische Hilfe geben."

    elif intent == "repeat":
        response = session_manager.get_last_response(session_id)

        if response is None:
            response = "Es gibt noch keine vorherige Antwort zum Wiederholen."

        return {
            "intent": intent,
            "response_text": response,
            "status": "repeat"
        }

    elif intent == "stop":
        response = "Die Wiedergabe wird gestoppt."
        return {
            "intent": intent,
            "response_text": response,
            "status": "stop"
        }

    elif intent == "date":
        response = f"Heute ist {weekday_name(selected_date)}, der {selected_date.strftime('%d.%m.%Y')}."

    elif intent == "activities":
        with db() as connection:
            rows = connection.execute(
                """
                SELECT title, start_time, location
                FROM activities
                WHERE date = ? AND status = 'published'
                ORDER BY start_time, id
                """,
                (date_text,),
            ).fetchall()

        if not rows:
            response = f"Für {selected_date.strftime('%d.%m.%Y')} ist kein veröffentlichter Aktivitätsplan verfügbar. Bitte fragen Sie das Pflegepersonal."
            status = "no_data"
        else:
            response = format_activities(rows)

            if selected_date != date.today():
                response = f"Am {weekday_name(selected_date)}: " + response

            status = "ok"

    elif intent == "meals":
        with db() as connection:
            rows = connection.execute(
                """
                SELECT meal_type, option_description
                FROM meals
                WHERE date = ? AND status = 'published'
                ORDER BY meal_type, id
                """,
                (date_text,),
            ).fetchall()

        if not rows:
            response = f"Für {selected_date.strftime('%d.%m.%Y')} ist kein veröffentlichter Speiseplan verfügbar. Bitte fragen Sie das Pflegepersonal."
            status = "no_data"
        else:
            meals = "; ".join(
                f"{row['meal_type']}: {row['option_description']}"
                for row in rows
            )
            response = f"Für {weekday_name(selected_date)} stehen auf dem Speiseplan: {meals}."
            status = "ok"

    elif intent == "follow_up":
        response = "Meinen Sie die nächste Aktivität? Bitte fragen Sie erneut nach dem Programm für heute."
        status = "clarification"

    else:
        response = "Das habe ich nicht verstanden. Bitte fragen Sie nach Aktivitäten, Mahlzeiten oder dem Datum."
        status = "clarification"

    session_manager.save_response(session_id, response)

    return {
        "intent": intent,
        "response_text": response,
        "status": status
    }


@app.post("/v1/admin/activities")
def create_activity(item: ActivityInput, x_admin_key: str | None = Header(default=None)):
    require_admin_key(x_admin_key)
    with db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO activities
            (title, description, date, start_time, end_time, location, status, updated_time)
            VALUES (?, ?, ?, ?, ?, ?, 'draft', datetime('now'))
            """,
            (item.title, item.description, item.date, item.start_time, item.end_time, item.location),
        )
        connection.execute(
            "INSERT INTO audit_records (staff_id, action, record_changed, timestamp) VALUES ('staff', 'create_draft', ?, datetime('now'))",
            (str(cursor.lastrowid),),
        )
    return {"id": cursor.lastrowid, "status": "draft"}


@app.post("/v1/admin/menus")
def create_meal(item: MealInput, x_admin_key: str | None = Header(default=None)):
    require_admin_key(x_admin_key)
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
    require_admin_key(x_admin_key)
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
