import os
import tempfile


fd, db_path = tempfile.mkstemp(suffix=".db")
os.close(fd)
os.environ["MIA_DB_PATH"] = db_path

from fastapi.testclient import TestClient

from backend.app.main import app


client = TestClient(app)


def test_health():
    response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_activity_dialogue():
    response = client.post("/v1/dialogue/turn", json={"text": "Was gibt es heute?"})
    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "activities"
    assert data["status"] == "ok"
    assert "Musikstunde" in data["response_text"]


def test_meal_dialogue():
    response = client.post("/v1/dialogue/turn", json={"text": "Was gibt es zum Mittagessen?"})
    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "meals"
    assert "Gemüseauflauf" in data["response_text"]


def test_help_dialogue_is_safe():
    response = client.post("/v1/dialogue/turn", json={"text": "Ich brauche Hilfe"})
    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "help"
    assert "Rufklingel" in data["response_text"]
    assert "medizinische" in data["response_text"]


def test_unknown_dialogue_clarifies():
    response = client.post("/v1/dialogue/turn", json={"text": "Erzähl mir einen Witz"})
    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "unknown"
    assert data["status"] == "clarification"

