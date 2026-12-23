import os
import sqlite3
import tempfile
from datetime import date
from backend.app.clock import local_today

import pytest


fd, db_path = tempfile.mkstemp(suffix=".db")
os.close(fd)
os.environ["MIA_DB_PATH"] = db_path

from fastapi.testclient import TestClient

import backend.app.db as db_module
from backend.app.main import app


client = TestClient(app)


@pytest.fixture
def admin_headers(monkeypatch):
    key = "test-admin-key"
    monkeypatch.setenv("MIA_ADMIN_API_KEY", key)
    return {"X-Admin-Key": key}


def create_resident_device(admin_headers, full_name="Test Resident"):
    resident_response = client.post(
        "/v1/admin/residents",
        headers=admin_headers,
        json={"full_name": full_name, "age": 82, "room_number": "R-101"},
    )
    assert resident_response.status_code == 200
    resident_id = resident_response.json()["id"]
    device_response = client.post(
        f"/v1/admin/residents/{resident_id}/devices",
        headers=admin_headers,
        json={"label": "Test tablet"},
    )
    assert device_response.status_code == 200
    return resident_id, device_response.json()["device_token"]


@pytest.fixture
def resident_device(admin_headers):
    return create_resident_device(admin_headers)


def test_health():
    response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_activity_dialogue(admin_headers, resident_device):
    resident_id, device_token = resident_device
    activity_response = client.post(
        "/v1/admin/activities",
        headers=admin_headers,
        json={
            "resident_id": resident_id,
            "title": "Spaziergang",
            "date": local_today().isoformat(),
            "start_time": "10:00",
            "location": "Innenhof",
        },
    )
    assert activity_response.status_code == 200
    client.post(
        "/v1/admin/publish",
        headers=admin_headers,
        json={"kind": "activity", "id": activity_response.json()["id"]},
    )

    response = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": device_token},
        json={"text": "Was gibt es heute?", "session_id": "test-session"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "activities"
    assert data["status"] == "ok"
    assert "Spaziergang" in data["response_text"]


def test_meal_dialogue(resident_device):
    _, device_token = resident_device
    response = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": device_token},
        json={"text": "Was gibt es zum Mittagessen?"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "meals"
    assert "Gemüseauflauf" in data["response_text"]


def test_help_dialogue_is_safe(resident_device):
    _, device_token = resident_device
    response = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": device_token},
        json={"text": "Ich brauche Hilfe"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "help"
    assert "Rufklingel" in data["response_text"]
    assert "medizinische" in data["response_text"]


def test_unknown_dialogue_clarifies(resident_device):
    _, device_token = resident_device
    response = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": device_token},
        json={"text": "Erzähl mir einen Witz"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "unknown"
    assert data["status"] == "clarification"


def test_admin_can_search_update_and_deactivate_residents(admin_headers):
    created = client.post(
        "/v1/admin/residents",
        headers=admin_headers,
        json={
            "full_name": "Ada Example",
            "age": 84,
            "preferred_name": "Ada",
            "voice_rate": 0.8,
            "voice_volume": 60,
        },
    )
    assert created.status_code == 200
    resident_id = created.json()["id"]

    search = client.get(
        "/v1/admin/residents",
        headers=admin_headers,
        params={"q": "Ada"},
    )
    assert [resident["id"] for resident in search.json()["residents"]] == [resident_id]

    updated = client.put(
        f"/v1/admin/residents/{resident_id}",
        headers=admin_headers,
        json={
            "full_name": "Ada Example",
            "age": 84,
            "preferred_name": "Ada",
            "room_number": "204",
            "voice_rate": 0.9,
            "voice_volume": 75,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["room_number"] == "204"
    assert updated.json()["voice_volume"] == 75

    deactivated = client.post(
        f"/v1/admin/residents/{resident_id}/deactivate",
        headers=admin_headers,
    )
    assert deactivated.status_code == 200
    inactive_search = client.get(
        "/v1/admin/residents",
        headers=admin_headers,
        params={"q": "Ada", "include_inactive": "true"},
    )
    assert inactive_search.json()["residents"][0]["is_active"] is False


def test_resident_profile_validation_requires_age_or_authorized_contact(admin_headers):
    missing_age = client.post(
        "/v1/admin/residents",
        headers=admin_headers,
        json={"full_name": "No Age"},
    )
    assert missing_age.status_code == 422

    unauthorized_contact = client.post(
        "/v1/admin/residents",
        headers=admin_headers,
        json={
            "full_name": "No Consent",
            "age": 80,
            "emergency_contact": "Example contact",
        },
    )
    assert unauthorized_contact.status_code == 422

    authorized_contact = client.post(
        "/v1/admin/residents",
        headers=admin_headers,
        json={
            "full_name": "Authorized Contact",
            "age": 80,
            "emergency_contact": "Example contact",
            "emergency_contact_authorized": True,
        },
    )
    assert authorized_contact.status_code == 200
    assert authorized_contact.json()["emergency_contact_authorized"] is True


def test_device_token_is_required_and_revocable(admin_headers, resident_device):
    resident_id, device_token = resident_device
    without_token = client.post(
        "/v1/dialogue/turn",
        json={"text": "Was gibt es heute?"},
    )
    assert without_token.status_code == 401

    invalid_token = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": "invalid"},
        json={"text": "Was gibt es heute?"},
    )
    assert invalid_token.status_code == 401

    valid_token = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": device_token},
        json={"text": "Was gibt es heute?"},
    )
    assert valid_token.status_code == 200

    device = client.post(
        f"/v1/admin/residents/{resident_id}/devices",
        headers=admin_headers,
        json={"label": "Revoked tablet"},
    ).json()
    revoked = client.delete(
        f"/v1/admin/devices/{device['device_id']}",
        headers=admin_headers,
    )
    assert revoked.status_code == 200
    rejected = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": device["device_token"]},
        json={"text": "Was gibt es heute?"},
    )
    assert rejected.status_code == 401


def test_repeat_response_is_isolated_by_device_and_session(admin_headers, resident_device):
    resident_id, token = resident_device
    no_previous_answer = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": token},
        json={"text": "Bitte wiederholen", "session_id": "session-a"},
    )
    assert "keine vorherige Antwort" in no_previous_answer.json()["response_text"]

    activity = client.post(
        "/v1/admin/activities",
        headers=admin_headers,
        json={
            "resident_id": resident_id,
            "title": "Frühstück",
            "date": local_today().isoformat(),
            "start_time": "08:00",
            "location": "Speisesaal",
        },
    ).json()
    client.post(
        "/v1/admin/publish",
        headers=admin_headers,
        json={"kind": "activity", "id": activity["id"]},
    )
    previous_answer = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": token},
        json={"text": "Was gibt es heute?", "session_id": "session-a"},
    ).json()["response_text"]
    repeated_answer = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": token},
        json={"text": "Bitte wiederholen", "session_id": "session-a"},
    ).json()["response_text"]
    assert repeated_answer == previous_answer

    _, other_token = create_resident_device(admin_headers, "Other Resident")
    other_session_answer = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": other_token},
        json={"text": "Bitte wiederholen", "session_id": "session-a"},
    ).json()["response_text"]
    assert "keine vorherige Antwort" in other_session_answer


def test_devices_only_receive_their_residents_activities(admin_headers):
    resident_a, token_a = create_resident_device(admin_headers, "Resident A")
    resident_b, token_b = create_resident_device(admin_headers, "Resident B")
    for resident_id, title in (
        (resident_a, "Physiotherapie A"),
        (resident_b, "Physiotherapie B"),
    ):
        created = client.post(
            "/v1/admin/activities",
            headers=admin_headers,
            json={
                "resident_id": resident_id,
                "title": title,
                "date": local_today().isoformat(),
                "start_time": "11:00",
                "location": "Therapieraum",
            },
        )
        assert created.status_code == 200
        published = client.post(
            "/v1/admin/publish",
            headers=admin_headers,
            json={"kind": "activity", "id": created.json()["id"]},
        )
        assert published.status_code == 200

    answer_a = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": token_a},
        json={"text": "Was gibt es heute?"},
    ).json()["response_text"]
    answer_b = client.post(
        "/v1/dialogue/turn",
        headers={"X-MIA-Device-Token": token_b},
        json={"text": "Was gibt es heute?"},
    ).json()["response_text"]
    assert "Physiotherapie A" in answer_a
    assert "Physiotherapie B" not in answer_a
    assert "Physiotherapie B" in answer_b
    assert "Physiotherapie A" not in answer_b


def test_existing_resident_table_adds_authorization_column(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE residents (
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
                is_active INTEGER NOT NULL DEFAULT 1,
                created_time TEXT NOT NULL,
                updated_time TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO residents (full_name, created_time, updated_time)
            VALUES ('Existing Resident', datetime('now'), datetime('now'))
            """
        )

    monkeypatch.setattr(db_module, "DB_PATH", str(db_path))
    db_module.init_db()

    with db_module.db() as connection:
        resident = connection.execute(
            "SELECT full_name, emergency_contact_authorized FROM residents"
        ).fetchone()
    assert resident["full_name"] == "Existing Resident"
    assert resident["emergency_contact_authorized"] == 0



def test_merged_speech_requires_device(resident_device):
    files = {'audio': ('empty.ogg', b'', 'audio/ogg')}
    assert client.post('/v1/speech/transcribe', files=files).status_code == 401
    assert client.post('/v1/speech/transcribe', files=files, headers={'X-MIA-Device-Token': resident_device[1]}).status_code == 422


def test_merged_date_and_meal_filter(resident_device):
    headers = {'X-MIA-Device-Token': resident_device[1]}
    assert client.get('/v1/activities?date=2026-02-30', headers=headers).status_code == 422
    response = client.get('/v1/menus', params={'date': local_today().isoformat(), 'meal_type': 'Mittagessen'}, headers=headers)
    assert response.status_code == 200
    assert response.json()['meals']
    assert all(m['meal_type'] == 'Mittagessen' for m in response.json()['meals'])
    result = client.post('/v1/dialogue/turn', headers=headers, json={'text':'Was passiert am 30.02.2026?'})
    assert result.json()['status'] == 'clarification'


def test_merged_followup_is_resident_scoped(admin_headers, resident_device):
    resident_id, token = resident_device
    other_id, other_token = create_resident_device(admin_headers)
    for rid, title, start in [(resident_id, 'First', '09:00'), (resident_id, 'Second', '10:00'), (other_id, 'Private', '09:30')]:
        r = client.post('/v1/admin/activities', headers=admin_headers, json={'resident_id':rid,'title':title,'date':local_today().isoformat(),'start_time':start})
        assert r.status_code == 200
        assert client.post('/v1/admin/publish', headers=admin_headers, json={'kind':'activity','id':r.json()['id']}).status_code == 200
    def ask(t, text):
        return client.post('/v1/dialogue/turn', headers={'X-MIA-Device-Token':t}, json={'text':text,'session_id':'merge-test'}).json()
    assert 'Private' not in ask(token, 'Was gibt es heute?')['response_text']
    # Shared starter activities are now visible; advance through the combined schedule.
    assert 'First' in ask(token, 'Und danach?')['response_text']
    assert 'Musikstunde' in ask(token, 'Und danach?')['response_text']
    assert 'Second' in ask(token, 'Und danach?')['response_text']
    assert ask(other_token, 'Und danach?')['status'] == 'clarification'


def test_admin_schedule_and_shared_visibility(admin_headers, resident_device):
    rid, token = resident_device
    other, _ = create_resident_device(admin_headers)
    day = '2030-01-07'
    with db_module.db() as conn:
        for owner, title, status in [(None,'Shared','published'),(rid,'Own','published'),(other,'Other','published'),(None,'Draft','draft')]:
            conn.execute("INSERT INTO activities (resident_id,title,date,status,updated_time) VALUES (?,?,?,?,datetime('now'))", (owner,title,day,status))
        conn.execute("INSERT INTO meals (date,meal_type,option_description,status,updated_time) VALUES (?, 'Mittagessen','Suppe','published',datetime('now'))", (day,))
    url = f'/v1/admin/schedule?start_date={day}&end_date=2030-01-13'
    assert client.get(url).status_code == 401
    response = client.get(url, headers=admin_headers)
    assert response.status_code == 200
    assert {a['title'] for a in response.json()['activities']} == {'Shared','Own','Other','Draft'}
    assert response.json()['meals'][0]['option_description'] == 'Suppe'
    visible = client.get(f'/v1/activities?date={day}', headers={'X-MIA-Device-Token':token})
    assert {a['title'] for a in visible.json()['activities']} == {'Shared','Own'}
    assert client.get('/v1/admin/schedule?start_date=2030-01-07&end_date=2030-01-14',headers=admin_headers).status_code == 422


def test_schedule_requires_configured_key(monkeypatch):
    monkeypatch.delenv('MIA_ADMIN_API_KEY', raising=False)
    assert client.get('/v1/admin/schedule?start_date=2030-01-07&end_date=2030-01-07').status_code == 503


def test_local_synthesis_mocked(resident_device, monkeypatch):
    import io
    import wave
    from backend.app import tts

    class FakeVoice:
        def synthesize_wav(self, text, wav):
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b'\x00\x00' * 160)

    monkeypatch.setattr(tts, 'get_voice', lambda: FakeVoice())
    url = '/v1/speech/synthesize'
    assert client.post(url, json={'text':'Hallo'}).status_code == 401
    response = client.post(url, json={'text':'Hallo'}, headers={'X-MIA-Device-Token':resident_device[1]})
    assert response.status_code == 200
    assert response.headers['content-type'] == 'audio/wav'
    with wave.open(io.BytesIO(response.content)) as wav:
        assert wav.getnframes() == 160


def test_time_aware_activities(admin_headers, resident_device, monkeypatch):
    from datetime import datetime
    from backend.app import main
    class FixedClock(datetime):
        @classmethod
        def now(cls):
            return cls.combine(local_today(), datetime.strptime("10:30", "%H:%M").time())
    monkeypatch.setattr(main, "local_now", FixedClock.now)
    rid, token = resident_device
    other, _ = create_resident_device(admin_headers)
    with db_module.db() as conn:
        for owner, title, start, status in [(rid,"Own appointment","11:00","published"), (other,"Hidden appointment","10:45","published"), (rid,"Draft appointment","10:40","draft")]:
            conn.execute("INSERT INTO activities (resident_id,title,date,start_time,status,updated_time) VALUES (?,?,?,?,?,datetime('now'))", (owner,title,local_today().isoformat(),start,status))
    def ask(text):
        return client.post('/v1/dialogue/turn', headers={'X-MIA-Device-Token':token}, json={'text':text}).json()
    answer = ask('Was kommt als Nächstes?')
    assert answer['intent'] == 'next_activity'
    assert 'Own appointment' in answer['response_text']
    assert 'Hidden appointment' not in answer['response_text']
    assert 'Draft appointment' not in answer['response_text']
    assert 'Mittagessen' in ask('Und danach?')['response_text']
    answer = ask('Was steht heute Nachmittag auf dem Programm?')
    assert 'Sitzgymnastik' in answer['response_text']
    assert 'Musikstunde' not in answer['response_text']
    assert ask('Was machen wir heute Abend?')['status'] == 'no_data'
    assert 'Musikstunde' in ask('Was gibt es heute Morgen?')['response_text']


@pytest.mark.parametrize("kind,endpoint,payload", [
    ("activity", "activities", {"resident_id": None, "title": "Shared CRUD test", "start_time": "16:00"}),
    ("meal", "menus", {"meal_type": "Mittagessen", "option_description": "CRUD test meal"}),
])
def test_schedule_edit_delete(admin_headers, resident_device, kind, endpoint, payload):
    payload = {**payload, "date": "2031-01-02"}
    url = f"/v1/admin/{endpoint}"
    created = client.post(url, headers=admin_headers, json=payload)
    assert created.status_code == 200
    entry_id = created.json()["id"]
    path = f"{url}/{entry_id}"
    assert client.put(path, json=payload).status_code == 401
    assert client.delete(path).status_code == 401
    assert client.post("/v1/admin/publish", headers=admin_headers, json={"kind":kind,"id":entry_id}).status_code == 200
    token_headers = {"X-MIA-Device-Token": resident_device[1]}
    public_url = f"/v1/{endpoint}?date=2031-01-02"
    key = "activities" if kind == "activity" else "meals"
    def visible():
        return entry_id in [r["id"] for r in client.get(public_url, headers=token_headers).json()[key]]
    assert visible()
    field = "title" if kind == "activity" else "option_description"
    payload[field] = "Updated CRUD test"
    assert client.put(path, headers=admin_headers, json=payload).json()["status"] == "draft"
    assert not visible()
    assert client.post("/v1/admin/publish", headers=admin_headers, json={"kind":kind,"id":entry_id}).status_code == 200
    assert visible()
    assert client.delete(path, headers=admin_headers).json()["status"] == "deleted"
    assert not visible()
    assert client.delete(path, headers=admin_headers).status_code == 404


def test_admin_residents_fail_closed_without_key(monkeypatch):
    monkeypatch.delenv("MIA_ADMIN_API_KEY", raising=False)
    assert client.get("/v1/admin/residents").status_code == 503
    assert client.post("/v1/admin/residents", json={"full_name":"Demo","age":80}).status_code == 503


def test_device_preferences_are_authenticated_and_scoped(admin_headers, resident_device):
    rid, token = resident_device
    other_id, other_token = create_resident_device(admin_headers, "Other")
    assert client.put(f"/v1/admin/residents/{rid}", headers=admin_headers,
                      json={"full_name":"Demo","age":80,"preferred_name":"Demo A","voice_rate":0.8,"voice_volume":45}).status_code == 200
    assert client.get("/v1/device").status_code == 401
    assert client.get("/v1/device", headers={"X-MIA-Device-Token":"wrong"}).status_code == 401
    data = client.get("/v1/device", headers={"X-MIA-Device-Token":token}).json()
    assert data == {"preferred_name":"Demo A","preferred_language":"de","voice_rate":0.8,"voice_volume":45,"effective_language":"de","language_supported":True}
    other = client.get("/v1/device", headers={"X-MIA-Device-Token":other_token}).json()
    assert other["preferred_name"] != "Demo A"


def test_next_activity_in_current_minute_and_future_day(admin_headers, resident_device, monkeypatch):
    from datetime import datetime
    from backend.app import main
    now = datetime(2040, 12, 31, 23, 45, 59)
    monkeypatch.setattr(main, "local_now", lambda: now)
    rid, token = resident_device
    other, _ = create_resident_device(admin_headers)
    with db_module.db() as conn:
        for owner, title, day, start, status in [
            (rid,"Current minute","2040-12-31","23:45","published"),
            (other,"Other private","2041-01-01","08:00","published"),
            (rid,"Draft future","2041-01-01","09:00","draft"),
            (rid,"Next day","2041-01-01","10:00","published"),
        ]:
            conn.execute("INSERT INTO activities(resident_id,title,date,start_time,status,updated_time) VALUES(?,?,?,?,?,datetime('now'))", (owner,title,day,start,status))
    def ask(text):
        return client.post("/v1/dialogue/turn",headers={"X-MIA-Device-Token":token},json={"text":text}).json()
    assert "Current minute" in ask("Was kommt als Nächstes?")["response_text"]
    now = now.replace(minute=46)
    answer=ask("Was kommt als Nächstes?")
    assert "Morgen" in answer["response_text"]
    assert "Next day" in answer["response_text"]
    assert "Other private" not in answer["response_text"]
    assert "Draft future" not in answer["response_text"]
    assert ask("Was kommt heute als Nächstes?")["status"]=="no_data"


def test_recurring_activities_publish_and_resident_isolation(admin_headers, resident_device):
    rid, token = resident_device
    _, other_token = create_resident_device(admin_headers, "Other recurrence resident")
    payload = {"resident_id": rid, "title": "Private recurring music", "date": "2042-06-01",
               "start_time": "10:00", "priority": "high", "recurrence": "daily",
               "recurrence_until": "2042-06-03"}
    created = client.post("/v1/admin/activities", headers=admin_headers, json=payload)
    assert created.status_code == 200
    data = created.json()
    assert data["created_count"] == 3 and data["status"] == "draft"
    assert data["last_date"] == "2042-06-03"
    series = data["series_id"]
    def own_rows(day, device_token):
        return client.get("/v1/activities", params={"date": day},
                          headers={"X-MIA-Device-Token": device_token}).json()["activities"]
    assert not own_rows("2042-06-02", token)
    schedule = client.get("/v1/admin/schedule", headers=admin_headers,
                          params={"start_date": "2042-06-01", "end_date": "2042-06-03"}).json()
    rows = [r for r in schedule["activities"] if r["series_id"] == series]
    assert [r["date"] for r in rows] == ["2042-06-01", "2042-06-02", "2042-06-03"]
    assert all(r["priority"] == "high" and r["series_frequency"] == "daily" and r["status"] == "draft" for r in rows)
    url = f"/v1/admin/activity-series/{series}/publish"
    assert client.post(url).status_code == 401
    assert client.post(url, headers=admin_headers).json()["published_count"] == 3
    assert client.post(url, headers=admin_headers).json()["published_count"] == 0
    assert own_rows("2042-06-02", token)[0]["title"] == payload["title"]
    assert not own_rows("2042-06-02", other_token)
    assert not own_rows("2042-06-04", token)


@pytest.mark.parametrize("frequency,start,end,expected", [
    ("weekly", "2026-12-30", "2027-01-20", ["2026-12-30","2027-01-06","2027-01-13","2027-01-20"]),
    ("monthly", "2027-01-31", "2027-04-30", ["2027-01-31","2027-03-31"]),
    ("monthly", "2028-01-29", "2028-03-29", ["2028-01-29","2028-02-29","2028-03-29"]),
    ("daily", "2027-03-27", "2027-03-29", ["2027-03-27","2027-03-28","2027-03-29"]),
])
def test_calendar_recurrence(frequency, start, end, expected):
    from backend.app.recurrence import occurrence_dates
    assert [d.isoformat() for d in occurrence_dates(date.fromisoformat(start), frequency,
                                                     date.fromisoformat(end))] == expected


@pytest.mark.parametrize("changes", [
    {"recurrence": "daily"},
    {"recurrence": "weekly", "recurrence_until": "2041-12-31"},
    {"recurrence": "daily", "recurrence_until": "2043-01-02"},
    {"recurrence": "none", "recurrence_until": "2042-01-02"},
    {"recurrence": "hourly", "recurrence_until": "2042-01-02"},
    {"priority": "urgent"},
])
def test_invalid_recurrence_or_priority(admin_headers, changes):
    payload = {"resident_id": None, "title": "Invalid recurrence test", "date": "2042-01-01", **changes}
    assert client.post("/v1/admin/activities", headers=admin_headers, json=payload).status_code == 422
    with db_module.db() as conn:
        assert not conn.execute("SELECT id FROM activities WHERE title=?", (payload["title"],)).fetchone()


def test_priority_tiebreak_and_voice(admin_headers, resident_device, monkeypatch):
    from datetime import datetime
    from backend.app import main
    rid, token = resident_device
    monkeypatch.setattr(main, "local_now", lambda: datetime(2043, 5, 1, 9, 0))
    with db_module.db() as conn:
        for title, start, priority in [("Normal event","10:00","normal"), ("High event","10:00","high"),
                                        ("Low event","10:00","low"), ("Later high event","11:00","high")]:
            conn.execute("INSERT INTO activities(resident_id,title,date,start_time,priority,status,updated_time) VALUES(?,?,?,?,?,'published',datetime('now'))",
                         (rid,title,"2043-05-01",start,priority))
    headers = {"X-MIA-Device-Token": token}
    rows = client.get("/v1/activities?date=2043-05-01", headers=headers).json()["activities"]
    assert [r["title"] for r in rows] == ["High event","Normal event","Low event","Later high event"]
    response = client.post("/v1/dialogue/turn", headers=headers, json={"text":"Was kommt als Nächstes?"})
    assert "Wichtig: High event" in response.json()["response_text"]
    assert "Later high event" not in response.json()["response_text"]


def test_recurrence_edit_one_cancel_future(admin_headers, monkeypatch):
    from backend.app import main
    monkeypatch.setattr(main, "local_today", lambda: date(2044, 1, 2))
    payload = {"resident_id": None, "title": "Series edit test", "date": "2044-01-01",
               "priority": "high", "recurrence":"daily", "recurrence_until":"2044-01-05"}
    created = client.post("/v1/admin/activities", headers=admin_headers,json=payload).json()
    series = created["series_id"]
    url = f"/v1/admin/activity-series/{series}"
    assert client.post(url+"/publish",headers=admin_headers).json()["published_count"] == 5
    def rows():
        with db_module.db() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM activities WHERE series_id=? ORDER BY date",(series,))]
    entries = rows()
    second = entries[1]
    path = "/v1/admin/activities/"+str(second["id"])
    edit = {"resident_id": None, "title": "Only this date", "date": "2044-01-02"}
    assert client.put(path,headers=admin_headers,json={**edit,"date":"2044-01-03"}).status_code == 409
    assert client.put(path,headers=admin_headers,json={**edit,"recurrence":"daily","recurrence_until":"2044-01-03"}).status_code == 422
    assert client.put(path,headers=admin_headers,json=edit).status_code == 200
    entries = rows()
    assert entries[1]["title"]=="Only this date" and entries[1]["priority"]=="high"
    assert entries[1]["status"]=="draft" and entries[2]["status"]=="published"
    assert entries[0]["title"] == payload["title"]
    assert client.delete("/v1/admin/activities/"+str(entries[2]["id"]), headers=admin_headers).status_code == 200
    assert len(rows()) == 4
    assert client.delete(url,params={"from_date":"2044-01-04"}).status_code == 401
    assert client.delete(url,headers=admin_headers,params={"from_date":"2044-01-01"}).status_code == 422
    assert client.delete(url,headers=admin_headers,params={"from_date":"2044-01-04"}).json()["deleted_count"] == 2
    assert [r["date"] for r in rows()] == ["2044-01-01","2044-01-02"]


def test_existing_activities_migrate_without_data_loss(tmp_path, monkeypatch):
    old_db = tmp_path / "old.db"
    with sqlite3.connect(old_db) as conn:
        conn.executescript("""
        CREATE TABLE activities(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            description TEXT, date TEXT NOT NULL, start_time TEXT, end_time TEXT, location TEXT,
            status TEXT NOT NULL DEFAULT 'draft', version INTEGER NOT NULL DEFAULT 1, updated_time TEXT NOT NULL);
        INSERT INTO activities(id,title,date,status,version,updated_time)
        VALUES(42,'Existing activity','2045-01-01','published',3,'2026-12-23');
        """)
    monkeypatch.setattr(db_module, "DB_PATH", str(old_db))
    db_module.init_db()
    db_module.init_db()
    with db_module.db() as conn:
        row = dict(conn.execute("SELECT * FROM activities WHERE id=42").fetchone())
        assert row["title"] == "Existing activity" and row["status"] == "published" and row["version"] == 3
        assert row["priority"] == "normal" and row["series_id"] is None


def fixed_reminder_clock(monkeypatch, year=2047, month=2, day=1, hour=10, minute=0, second=0):
    from datetime import datetime
    from backend.app import main
    from backend.app.clock import CARE_TIMEZONE
    moment = datetime(year,month,day,hour,minute,second,tzinfo=CARE_TIMEZONE)
    monkeypatch.setattr(main,"local_now",lambda: moment)
    return moment


def reminder_activity(admin_headers, rid, day="2047-02-01", start="10:10", lead=10,
                      title="Reminder test", priority="normal", publish=True, **extra):
    payload = {"resident_id":rid,"date":day,"title":title,"start_time":start,
               "location":"Gemeinschaftsraum","priority":priority,"reminder_minutes":lead,**extra}
    response = client.post("/v1/admin/activities",headers=admin_headers,json=payload)
    assert response.status_code == 200,response.text
    result = response.json()
    if publish:
        if result["series_id"]:
            assert client.post(f"/v1/admin/activity-series/{result['series_id']}/publish",headers=admin_headers).status_code==200
        else:
            assert client.post("/v1/admin/publish",headers=admin_headers,json={"kind":"activity","id":result["id"]}).status_code==200
    return result


def test_reminders_are_published_scoped_and_due(admin_headers,resident_device,monkeypatch):
    from datetime import timedelta
    from backend.app import main
    now=fixed_reminder_clock(monkeypatch)
    rid,token=resident_device
    other_id,other_token=create_resident_device(admin_headers,"Private other")
    own=reminder_activity(admin_headers,rid,title="Own reminder",priority="high")
    shared=reminder_activity(admin_headers,None,title="Shared reminder")
    other=reminder_activity(admin_headers,other_id,title="Other reminder")
    reminder_activity(admin_headers,rid,title="Draft reminder",publish=False)
    reminder_activity(admin_headers,rid,title="Future reminder",start="10:11")
    reminder_activity(admin_headers,rid,title="Expired reminder",start="09:55")
    reminder_activity(admin_headers,rid,title="Disabled reminder",lead=None)
    headers={"X-MIA-Device-Token":token}
    assert client.get("/v1/reminders").status_code==401
    result=client.get("/v1/reminders",headers=headers)
    assert result.headers["cache-control"]=="no-store"
    rows=result.json()["reminders"]
    assert {r["activity_id"] for r in rows}=={own["id"],shared["id"]}
    assert "Wichtige Erinnerung" in rows[0]["text"]
    assert {r["activity_id"] for r in client.get("/v1/reminders",headers={"X-MIA-Device-Token":other_token}).json()["reminders"]}=={shared["id"],other["id"]}
    monkeypatch.setattr(main,"local_now",lambda: now-timedelta(seconds=1))
    assert own["id"] not in [r["activity_id"] for r in client.get("/v1/reminders",headers=headers).json()["reminders"]]


def test_acknowledgement_is_per_device_persistent_and_idempotent(admin_headers,resident_device,monkeypatch):
    fixed_reminder_clock(monkeypatch,day=2)
    rid,token=resident_device
    _,other_token=create_resident_device(admin_headers)
    shared=reminder_activity(admin_headers,None,day="2047-02-02",title="Shared acknowledgement")
    private=reminder_activity(admin_headers,rid,day="2047-02-02",title="Private acknowledgement")
    headers={"X-MIA-Device-Token":token}
    other_headers={"X-MIA-Device-Token":other_token}
    def due(h):
        return client.get("/v1/reminders",headers=h).json()["reminders"]
    row=next(r for r in due(headers) if r["activity_id"]==shared["id"])
    path=f"/v1/reminders/{shared['id']}/acknowledge";payload={"version":row["version"]}
    assert client.post(path,json=payload).status_code==401
    assert client.post(f"/v1/reminders/{private['id']}/acknowledge",headers=other_headers,json=payload).status_code==404
    assert client.post(path,headers=headers,json={"version":row["version"]+1}).status_code==409
    assert client.post(path,headers=headers,json=payload).json()["status"]=="acknowledged"
    assert client.post(path,headers=headers,json=payload).json()["status"]=="acknowledged"
    db_module.init_db()
    assert shared["id"] not in [r["activity_id"] for r in due(headers)]
    assert shared["id"] in [r["activity_id"] for r in due(other_headers)]
    # Publishing the same already-published row does not re-trigger an acknowledged reminder.
    assert client.post("/v1/admin/publish",headers=admin_headers,json={"kind":"activity","id":shared["id"]}).status_code==200
    assert shared["id"] not in [r["activity_id"] for r in due(headers)]
    assert shared["id"] in [r["id"] for r in client.get("/v1/activities?date=2047-02-02",headers=headers).json()["activities"]]


def test_edit_off_and_delete_reminder(admin_headers,resident_device,monkeypatch):
    fixed_reminder_clock(monkeypatch,day=3)
    rid,token=resident_device;headers={"X-MIA-Device-Token":token}
    act=reminder_activity(admin_headers,rid,day="2047-02-03")
    path=f"/v1/admin/activities/{act['id']}"
    def rows():
        return client.get("/v1/reminders",headers=headers).json()["reminders"]
    first=next(r for r in rows() if r["activity_id"]==act["id"])
    ack=f"/v1/reminders/{act['id']}/acknowledge"
    assert client.post(ack,headers=headers,json={"version":first["version"]}).status_code==200
    payload={"resident_id":rid,"title":"Updated reminder","date":"2047-02-03","start_time":"10:05","reminder_minutes":5}
    assert client.put(path,headers=admin_headers,json=payload).status_code==200
    assert not rows()
    assert client.post("/v1/admin/publish",headers=admin_headers,json={"kind":"activity","id":act["id"]}).status_code==200
    later=next(r for r in rows() if r["activity_id"]==act["id"])
    assert later["version"]!=first["version"] and later["title"]=="Updated reminder"
    assert client.post(ack,headers=headers,json={"version":first["version"]}).status_code==409
    assert client.put(path,headers=admin_headers,json={**payload,"reminder_minutes":None}).status_code==200
    client.post("/v1/admin/publish",headers=admin_headers,json={"kind":"activity","id":act["id"]})
    assert not rows()
    assert client.delete(path,headers=admin_headers).status_code==200
    with db_module.db() as conn:
        assert not conn.execute("SELECT 1 FROM reminder_acknowledgements WHERE activity_id=?",(act["id"],)).fetchone()


def test_reminders_recurring_cross_midnight(admin_headers,resident_device,monkeypatch):
    from datetime import timedelta
    from backend.app import main
    now=fixed_reminder_clock(monkeypatch,day=4,hour=23,minute=55)
    rid,token=resident_device;headers={"X-MIA-Device-Token":token}
    result=reminder_activity(admin_headers,rid,day="2047-02-05",start="00:05",lead=10,recurrence="daily",recurrence_until="2047-02-06")
    def rows():return client.get("/v1/reminders",headers=headers).json()["reminders"]
    first=next(r for r in rows() if r["activity_id"]==result["id"])
    assert "Morgen" in first["text"]
    assert client.post(f"/v1/reminders/{first['activity_id']}/acknowledge",headers=headers,json={"version":first["version"]}).status_code==200
    monkeypatch.setattr(main,"local_now",lambda: now+timedelta(days=1))
    next_day=next(r for r in rows() if r["date"]=="2047-02-06")
    assert next_day["activity_id"]!=first["activity_id"]
    assert client.delete(f"/v1/admin/activity-series/{result['series_id']}",params={"from_date":"2047-02-06"},headers=admin_headers).status_code==200
    assert not rows()


@pytest.mark.parametrize("lead,start", [(10,None),(7,"10:00"),(-5,"10:00"),("10","10:00"),(True,"10:00")])
def test_invalid_reminder_inputs(admin_headers,lead,start):
    assert client.post("/v1/admin/activities",headers=admin_headers,json={"resident_id":None,"title":"Invalid reminder","date":"2047-02-01","start_time":start,"reminder_minutes":lead}).status_code==422


def test_reminder_dst_and_exact_boundary():
    from datetime import datetime, timedelta, timezone
    from backend.app.reminders import due_reminder, start_instant
    assert start_instant("2027-03-28","02:30") is None
    assert start_instant("2027-10-31","02:30")==datetime(2027,10,31,0,30,tzinfo=timezone.utc)
    row={"id":1,"title":"Test","date":"2027-03-28","start_time":"03:05","location":None,
         "priority":"normal","version":2,"reminder_minutes":10}
    start=start_instant(row["date"],row["start_time"])
    assert not due_reminder(row,start-timedelta(minutes=10,seconds=1))
    assert due_reminder(row,start-timedelta(minutes=10))
    assert due_reminder(row,start+timedelta(minutes=4,seconds=59))
    assert not due_reminder(row,start+timedelta(minutes=5))
    row["reminder_minutes"]=0
    assert not due_reminder(row,start-timedelta(seconds=1))
    assert due_reminder(row,start)


def test_reminder_migration_legacy_database(tmp_path,monkeypatch):
    old=tmp_path/"old-reminder.db"
    with sqlite3.connect(old) as conn:
        conn.executescript("""
        CREATE TABLE activities(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
          description TEXT,date TEXT NOT NULL,start_time TEXT,end_time TEXT,location TEXT,
          status TEXT NOT NULL DEFAULT 'draft',version INTEGER NOT NULL DEFAULT 1,updated_time TEXT NOT NULL,
          priority TEXT NOT NULL DEFAULT 'normal',series_id TEXT,series_frequency TEXT,series_until TEXT);
        INSERT INTO activities(id,title,date,status,version,updated_time,priority,series_id,series_frequency,series_until)
        VALUES(31,'Legacy','2047-02-01','published',4,'2026-12-23','high','demo-series','daily','2047-02-03');
        """)
    monkeypatch.setattr(db_module,"DB_PATH",str(old))
    db_module.init_db(); db_module.init_db()
    with db_module.db() as conn:
        row=conn.execute("SELECT * FROM activities WHERE id=31").fetchone()
        assert row["series_id"]=="demo-series" and row["priority"]=="high" and row["version"]==4
        assert row["reminder_minutes"] is None
        assert conn.execute("SELECT COUNT(*) FROM reminder_acknowledgements").fetchone()[0]==0


def test_reminder_requires_active_device_and_due_time(admin_headers,resident_device,monkeypatch):
    from backend.app.main import hash_device_token
    fixed_reminder_clock(monkeypatch,day=7)
    rid,token=resident_device
    act=reminder_activity(admin_headers,rid,day="2047-02-07",start="10:30",lead=5)
    headers={"X-MIA-Device-Token":token}
    assert client.post(f"/v1/reminders/{act['id']}/acknowledge",headers=headers,json={"version":2}).status_code==409
    with db_module.db() as conn:
        device_id=conn.execute("SELECT id FROM resident_devices WHERE token_hash=?",(hash_device_token(token),)).fetchone()["id"]
    assert client.delete(f"/v1/admin/devices/{device_id}",headers=admin_headers).status_code==200
    assert client.get("/v1/reminders",headers=headers).status_code==401
    assert client.post(f"/v1/reminders/{act['id']}/acknowledge",headers=headers,json={"version":2}).status_code==401


def participation_path(activity_id, resident_id=None):
    return f"/v1/admin/activities/{activity_id}/participation" + (f"/{resident_id}" if resident_id is not None else "")


def record_participation(headers, activity_id, resident_id, status, revision=0, version=2):
    return client.put(participation_path(activity_id,resident_id), headers=headers,
                      json={"status":status,"activity_version":version,"expected_revision":revision})


def participation_history_for(headers, rid, day="2048-01-03", **extra):
    return client.get("/v1/admin/participation-history",headers=headers,
                      params={"start_date":day,"end_date":day,"resident_id":rid,**extra})


def test_participation_auth_scope_and_draft(admin_headers,resident_device,monkeypatch):
    fixed_reminder_clock(monkeypatch,year=2048,month=1,day=3)
    rid,token=resident_device
    other,_=create_resident_device(admin_headers)
    act=reminder_activity(admin_headers,rid,day="2048-01-03",start="09:00",lead=None)
    aid=act["id"]
    device={"X-MIA-Device-Token":token}
    assert client.get(participation_path(aid),headers=device).status_code==401
    assert record_participation(device,aid,rid,"completed").status_code==401
    assert participation_history_for(device,rid).status_code==401
    rows=client.get(participation_path(aid),headers=admin_headers).json()["residents"]
    assert [(r["resident_id"],r["status"],r["revision"]) for r in rows]==[(rid,"scheduled",0)]
    assert record_participation(admin_headers,aid,other,"completed").status_code==404
    assert record_participation(admin_headers,aid,rid,"invalid").status_code==422
    draft=reminder_activity(admin_headers,rid,day="2048-01-03",lead=None,publish=False)
    assert client.get(participation_path(draft["id"]),headers=admin_headers).status_code==404
    assert record_participation(admin_headers,draft["id"],rid,"completed").status_code==404


def test_participation_future_and_shared_isolation(admin_headers,resident_device,monkeypatch):
    fixed_reminder_clock(monkeypatch,year=2048,month=1,day=4)
    rid,token=resident_device
    other_id,other_token=create_resident_device(admin_headers)
    aid=reminder_activity(admin_headers,None,day="2048-01-04",start="10:10")["id"]
    assert record_participation(admin_headers,aid,rid,"completed").status_code==422
    assert record_participation(admin_headers,aid,rid,"in_progress").status_code==422
    assert record_participation(admin_headers,aid,rid,"not_attended").status_code==422
    assert record_participation(admin_headers,aid,rid,"cancelled").json()["revision"]==1
    for person,tok,expected in [(rid,token,"cancelled"),(other_id,other_token,"scheduled")]:
        headers={"X-MIA-Device-Token":tok}
        rows=client.get("/v1/activities",headers=headers,params={"date":"2048-01-04"}).json()["activities"]
        assert next(row for row in rows if row["id"]==aid)["participation_status"]==expected
        reminders=client.get("/v1/reminders",headers=headers).json()["reminders"]
        assert (aid in [r["activity_id"] for r in reminders])==(expected=="scheduled")
    assert client.post(f"/v1/reminders/{aid}/acknowledge",headers={"X-MIA-Device-Token":token},json={"version":2}).status_code==409
    assert client.post(f"/v1/reminders/{aid}/acknowledge",headers={"X-MIA-Device-Token":other_token},json={"version":2}).status_code==200
    rows=client.get(participation_path(aid),headers=admin_headers).json()["residents"]
    assert next(r for r in rows if r["resident_id"]==other_id)["status"]=="scheduled"
    assert record_participation(admin_headers,aid,rid,"scheduled",1).json()["revision"]==2
    assert aid in [r["activity_id"] for r in client.get("/v1/reminders",headers={"X-MIA-Device-Token":token}).json()["reminders"]]


def test_participation_history_revision_and_delete(admin_headers,resident_device,monkeypatch):
    fixed_reminder_clock(monkeypatch,year=2048,month=1,day=3)
    rid,_=resident_device
    aid=reminder_activity(admin_headers,rid,day="2048-01-03",start="09:00",lead=None,title="Music test")["id"]
    assert record_participation(admin_headers,aid,rid,"in_progress").json()["revision"]==1
    assert record_participation(admin_headers,aid,rid,"completed").status_code==409
    assert record_participation(admin_headers,aid,rid,"completed",1).json()["revision"]==2
    assert record_participation(admin_headers,aid,rid,"completed",2).json()["revision"]==2
    assert record_participation(admin_headers,aid,rid,"not_attended",2).json()["revision"]==3
    assert record_participation(admin_headers,aid,rid,"scheduled",3).json()["revision"]==4
    response=participation_history_for(admin_headers,rid)
    assert response.headers["cache-control"]=="no-store"
    data=response.json()
    assert data["total"]==4
    assert [(h["previous_status"],h["status"]) for h in data["history"]]==[
        ("not_attended","scheduled"),("completed","not_attended"),("in_progress","completed"),("scheduled","in_progress")]
    assert participation_history_for(admin_headers,rid,status="completed").json()["total"]==1
    assert participation_history_for(admin_headers,rid,limit=1,offset=1).json()["history"][0]["revision"]==3
    assert client.delete(f"/v1/admin/activities/{aid}",headers=admin_headers).status_code==200
    assert all(r["activity_state"]=="deleted" and r["title"]=="Music test" for r in participation_history_for(admin_headers,rid).json()["history"])


def test_participation_version_reset_on_edit(admin_headers,resident_device,monkeypatch):
    fixed_reminder_clock(monkeypatch,year=2048,month=1,day=3)
    rid,_=resident_device
    aid=reminder_activity(admin_headers,rid,day="2048-01-03",start="09:00",lead=None)["id"]
    assert record_participation(admin_headers,aid,rid,"completed").status_code==200
    assert client.put(f"/v1/admin/activities/{aid}",headers=admin_headers,json={"resident_id":rid,"title":"Updated","date":"2048-01-03","start_time":"09:00"}).status_code==200
    assert client.post("/v1/admin/publish",headers=admin_headers,json={"kind":"activity","id":aid}).status_code==200
    data=client.get(participation_path(aid),headers=admin_headers).json()
    assert data["activity"]["version"]==4 and data["residents"][0]["status"]=="scheduled"
    assert record_participation(admin_headers,aid,rid,"not_attended",1,2).status_code==409
    row=participation_history_for(admin_headers,rid).json()["history"][0]
    assert row["activity_state"]=="previous_version" and row["title"]=="Reminder test"


def test_participation_next_activity_and_dialogue(admin_headers,resident_device,monkeypatch):
    fixed_reminder_clock(monkeypatch,year=2048,month=1,day=5)
    rid,token=resident_device
    aid=reminder_activity(admin_headers,rid,day="2048-01-05",start="10:00",lead=None,title="Completed test")["id"]
    assert record_participation(admin_headers,aid,rid,"completed").status_code==200
    cancelled=reminder_activity(admin_headers,rid,day="2048-01-05",start="10:05",lead=None,title="Cancelled test")["id"]
    assert record_participation(admin_headers,cancelled,rid,"cancelled").status_code==200
    reminder_activity(admin_headers,rid,day="2048-01-05",start="10:30",lead=None,title="Upcoming test")
    headers={"X-MIA-Device-Token":token}
    def ask(text):
        return client.post("/v1/dialogue/turn",headers=headers,json={"text":text,"session_id":"participation-demo"}).json()["response_text"]
    assert "Upcoming test" in ask("Was ist meine nächste Aktivität?")
    daily=ask("Was steht heute auf dem Plan?")
    assert "Abgeschlossen" in daily and "Teilnahme abgesagt" in daily
    assert "Upcoming test" in daily


def test_participation_migration_idempotent(tmp_path,monkeypatch):
    old=tmp_path/"old-participation.db"
    monkeypatch.setattr(db_module,"DB_PATH",str(old))
    db_module.init_db(); db_module.init_db()
    with db_module.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM activity_participation").fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM activity_participation_history").fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]==4
        assert conn.execute("PRAGMA integrity_check").fetchone()[0]=="ok"


def test_personalized_dialogue_and_live_preference_metadata(admin_headers,resident_device):
    rid,token=resident_device
    other_id,other_token=create_resident_device(admin_headers,"Private other")
    headers={"X-MIA-Device-Token":token}
    other_headers={"X-MIA-Device-Token":other_token}
    def update(name,rate,volume,language):
        response=client.put(f"/v1/admin/residents/{rid}",headers=admin_headers,json={
            "full_name":"Demo person","age":80,"preferred_name":name,
            "voice_rate":rate,"voice_volume":volume,"preferred_language":language,
            "general_notes":"Private notes","emergency_contact":"Dummy contact",
            "emergency_contact_authorized":True,
        })
        assert response.status_code==200,response.text
    def ask(text, h=headers):
        response=client.post("/v1/dialogue/turn",headers=h,json={"text":text,"session_id":"prefs-demo"})
        assert response.status_code==200,response.text
        assert response.headers["cache-control"]=="no-store"
        return response.json()
    update("Erika Demo",0.8,40,"de")
    first=ask("Hallo MIA")
    assert first["intent"]=="greeting" and "Erika Demo" in first["response_text"]
    answer=ask("Welches Datum haben wir?")
    assert "Erika Demo" in answer["response_text"]
    assert answer["preferences"]["voice_rate"]==0.8 and answer["preferences"]["voice_volume"]==40
    assert ask("Bitte wiederholen")["response_text"]==answer["response_text"]
    assert "Erika Demo" not in ask("Ich brauche Hilfe")["response_text"]
    assert "Erika Demo" not in ask("Hallo MIA",other_headers)["response_text"]
    assert "Private notes" not in str(answer) and "Dummy contact" not in str(answer)
    update("Rika Demo",0.6,0,"en")
    data=client.get("/v1/device",headers=headers)
    assert data.headers["cache-control"]=="no-store"
    assert data.json()["preferred_language"]=="en" and data.json()["effective_language"]=="de"
    assert data.json()["language_supported"] is False
    changed=ask("Hallo")
    assert "Rika Demo" in changed["response_text"] and "Erika Demo" not in changed["response_text"]
    assert changed["preferences"]==data.json()
    assert client.get("/v1/reminders",headers=headers).json()["preferences"]==data.json()
    assert client.get("/v1/reminders",headers=other_headers).json()["preferences"]["preferred_name"]!= "Rika Demo"


def test_personalization_missing_name_and_supported_variant(admin_headers,resident_device):
    rid,token=resident_device
    h={"X-MIA-Device-Token":token}
    assert client.put(f"/v1/admin/residents/{rid}",headers=admin_headers,
        json={"full_name":"Not approved for greeting","age":80,"preferred_language":"de-DE","preferred_name":"  "}).status_code==200
    data=client.get("/v1/device",headers=h).json()
    assert data["preferred_name"] is None and data["language_supported"] is True
    response=client.post("/v1/dialogue/turn",headers=h,json={"text":"Hallo MIA"}).json()
    assert "Not approved" not in response["response_text"] and response["response_text"].startswith("Hallo.")
