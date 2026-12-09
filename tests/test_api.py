import os
import sqlite3
import tempfile
from datetime import date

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
            "date": date.today().isoformat(),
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
            "date": date.today().isoformat(),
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
                "date": date.today().isoformat(),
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
    response = client.get('/v1/menus', params={'date': date.today().isoformat(), 'meal_type': 'Mittagessen'}, headers=headers)
    assert response.status_code == 200
    assert response.json()['meals']
    assert all(m['meal_type'] == 'Mittagessen' for m in response.json()['meals'])
    result = client.post('/v1/dialogue/turn', headers=headers, json={'text':'Was passiert am 30.02.2026?'})
    assert result.json()['status'] == 'clarification'


def test_merged_followup_is_resident_scoped(admin_headers, resident_device):
    resident_id, token = resident_device
    other_id, other_token = create_resident_device(admin_headers)
    for rid, title, start in [(resident_id, 'First', '09:00'), (resident_id, 'Second', '10:00'), (other_id, 'Private', '09:30')]:
        r = client.post('/v1/admin/activities', headers=admin_headers, json={'resident_id':rid,'title':title,'date':date.today().isoformat(),'start_time':start})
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
            return cls.combine(date.today(), datetime.strptime("10:30", "%H:%M").time())
    monkeypatch.setattr(main, "datetime", FixedClock)
    rid, token = resident_device
    other, _ = create_resident_device(admin_headers)
    with db_module.db() as conn:
        for owner, title, start, status in [(rid,"Own appointment","11:00","published"), (other,"Hidden appointment","10:45","published"), (rid,"Draft appointment","10:40","draft")]:
            conn.execute("INSERT INTO activities (resident_id,title,date,start_time,status,updated_time) VALUES (?,?,?,?,?,datetime('now'))", (owner,title,date.today().isoformat(),start,status))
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
