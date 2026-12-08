# MIA Voice Assistant

MIA (My Interactive Agent) is a German-first, voice-based assistant for older
adults in care homes. Its MVP provides deterministic information from published
activity and meal records, repeats the last response, and directs health or help
requests to care staff. It is not a general-purpose chatbot.

## Current implementation

### Resident assistant

- The resident screen sends spoken questions to the FastAPI dialogue endpoint.
- Press **Sprechen** to start each voice turn; the microphone is not always on.
- Speech recognition and speech output use browser-provided German speech
  capabilities. Browser support and installed German voices may vary.
- Volume and slower speech can be adjusted on the screen.
- The browser creates a session ID so repeat requests can refer to the prior
  answer from that session.

### Backend and staff interface

- FastAPI serves the resident screen at `/` and the staff screen at `/staff`.
- SQLite stores activities, meals, draft/published state, and audit records.
- Resident answers use published records only. The staff screen creates drafts
  and publishes activities and meals.
- `POST /v1/dialogue/turn` accepts `text` and an optional `session_id`.
- `GET /v1/activities?date=YYYY-MM-DD` and
  `GET /v1/menus?date=YYYY-MM-DD` return published records.
- Staff endpoints are `POST /v1/admin/activities`,
  `POST /v1/admin/menus`, and `POST /v1/admin/publish`.
- `GET /v1/health` checks the database connection.

## Run locally

Run these commands from the repository root in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn backend.app.main:app --reload
```

Open <http://127.0.0.1:8000> for the resident screen and
<http://127.0.0.1:8000/staff> for staff data entry.

To require a local staff API key, set it in the same PowerShell window before
starting the server:

```powershell
$env:MIA_ADMIN_API_KEY = "local-dev-key"
python -m uvicorn backend.app.main:app --reload
```

Enter the same key on the staff page. If `MIA_ADMIN_API_KEY` is unset or empty,
the local staff endpoints do not require a key. Do not use that configuration
for a deployed service.

The database path defaults to `mia.db` in the current working directory. Set
`MIA_DB_PATH` before starting the server to use a different local database.

## Schedule data

The SQLite database is local and is ignored by Git; it is not included in this
branch. A newly created, empty database receives demo activities and meals for
the date it is initialized. Existing databases are not automatically refreshed
with new demo data. For a current schedule, add records on `/staff` and publish
them. The resident assistant will not invent missing information.

Do not commit real resident or other personal information. If the team needs a
shared demo dataset, use anonymized sample records and document a repeatable
seed or import process.

## Known limitations and next steps

- Repeat-response state is currently in backend memory. It is lost when the
  backend restarts and is not shared across multiple backend worker processes.
- The API accepts a missing `session_id` and then uses `"default"`. Clients
  should send a unique session ID; the resident screen currently does so.
- Add automated tests for repeat with no prior answer, repeat within one
  session, and isolation between sessions.
- The current voice implementation uses browser speech services. Offline
  speech-to-text (such as Vosk or faster-whisper) and text-to-speech (such as
  Piper) have not been integrated or benchmarked.
- The actual care-home schedule data has not yet been added to the repository.

## Tests

Run the backend tests from the repository root:

```powershell
python -m pytest
```
