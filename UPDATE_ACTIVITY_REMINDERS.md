# MIA – automatic activity reminders

Source-only update for the 23 December recurring activities and priority update.
It does not include resident data, SQLite databases, secrets, audio or voice models.
Keep your existing project folder, .venv, models and intended database.

## Install on Windows

1. Stop the Uvicorn server with Ctrl+C. Back up the current source files or
   commit them before extracting the overlay. Back up the database while the
   server is stopped. Use the actual database path if it differs from mia_demo.db.

```powershell
cd "D:\Ragini\Digital engg\gate\mia-integration"
$backup = Join-Path $HOME "MIA-backups"
New-Item -ItemType Directory -Force $backup | Out-Null
Copy-Item .\mia_demo.db (Join-Path $backup "mia_demo-before-reminders-$(Get-Date -Format yyyyMMdd-HHmmss).db")
```

2. Extract into this existing project root and accept replacement of the listed
   files. Do not copy the files into a second nested project folder.
3. Activate the existing virtual environment, test and restart. No new packages
   are required beyond the previous update.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -v
$env:MIA_DB_PATH = "mia_demo.db"
$env:MIA_ADMIN_API_KEY = "local-dev-key"
$env:MIA_WHISPER_MODEL = "small"
python -m uvicorn backend.app.main:app --reload --port 8001
```

The example admin key is for local synthetic-data testing, not deployment.
Open http://127.0.0.1:8001/staff and http://127.0.0.1:8001. Refresh both tabs
with Ctrl+F5. Log into staff with the configured administrator key and use the
already-assigned resident device or assign a synthetic resident if necessary.

## Test a reminder

- In the staff UI click + Aktivität; choose the same resident assigned to the
  resident tab (or all residents).
- Enter a test activity "Musik-Erinnerung", today's date and a start time
  about three minutes from the current Berlin time. If this crosses midnight,
  use tomorrow's date. Set priority to Hoch, and set Erinnerung to
  "5 Minuten vorher". Select Einmalig for this test.
- Save as a draft. The reminder should not be visible in the resident tab yet.
- Publish the activity and leave the resident tab open and visible. It should
  display a reminder within approximately 10 seconds under normal local
  conditions. The reminder should be spoken if browser audio playback is allowed.
- Use Vorlesen (read aloud), Vorlesen stoppen (stop), or Verstanden
  (acknowledge). Verstanden closes this reminder and persists the acknowledgment
  for this device and this version of the activity across page reloads.
- Repeat with a daily recurring activity if desired. Each occurrence has its
  own reminder and acknowledgment.
- If sound is blocked or unavailable, the reminder remains visible and the
  resident can use Vorlesen. The sound toggle remembers the browser's automatic
  reading preference. MIA does not automatically interrupt microphone recording
  or a question/answer already being processed or played.

## Technical behavior and boundaries

- Staff select no reminder, at start, or 5/10/15/30/60 minutes early. A start
  time is required. Existing activities and newly created activities default
  to no reminder, and the same setting is copied to recurring occurrences.
- Startup adds a nullable reminder_minutes field, an index and a separate
  reminder_acknowledgements table without replacing existing activity rows.
- GET /v1/reminders uses the authenticated assigned device and returns only
  currently due published activities visible to its resident. POST
  /v1/reminders/{activity_id}/acknowledge persists the acknowledgment for that
  device and version, validates scope and timing, and is idempotent.
- Reminders become due at the selected offset and expire five minutes after the
  activity start. Berlin local dates and UTC elapsed-minute arithmetic handle
  day boundaries and DST. Nonexistent spring-forward start times do not
  produce reminders; ambiguous fall-back start times use the first occurrence.
- A genuinely edited and republished activity has a new version, so it may
  produce another reminder; republishing an already published entry is now
  idempotent. Deleting an activity deletes associated acknowledgments.
- Acknowledgment is not proof of audio delivery, attendance, activity
  completion, or receipt of care. The browser attempts automatic speech once
  per unacknowledged activity version per open page; refreshing before
  acknowledgment may repeat it. Multiple tabs or devices may each present it.
- Reminder polling is browser-based (approximately every 10 seconds while
  running). It is not push notification, background operating-system alarm,
  or a guaranteed delivery mechanism. Keep the resident page visible and the
  server available. Browser autoplay/permissions, sleep, missing offline voice
  model and network interruption can affect notifications or sound.
- This is a local non-emergency scheduling prototype. Do not use it as a
  medication, emergency or clinical alarm system. No individual staff logins,
  attendance/completion history or production monitoring is added here.

## Verification

67 tests passed (55 previous, 12 new) in Linux Python 3.12. The additional tests
check timing, device scope and revocation, draft visibility, midnight,
DST boundaries, recurrence, acknowledgment persistence, editing/cancellation,
validation and existing database migration. Existing FastAPI startup
deprecation warnings remain. Browser playback was tested with a small simulated
WAV and autoplay enabled in headless Chromium; real Piper/Windows voice and
browser audio permissions must be tested on your Windows computer.
