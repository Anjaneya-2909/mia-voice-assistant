# MIA – Activity completion and participation history

This is an incremental source-code update for the December 23 activity-reminders version. It adds no external dependencies and includes no database, resident records, device tokens, environment secrets or speech models.

## Install on Windows

Stop the running server (Ctrl+C). Back up your existing project (or at least its database and changed files) before extracting the archive into the existing project root. Retain your existing .venv, .env, speech models and database. Do not copy a database from another project. Example:

```powershell
cd "D:\Ragini\Digital engg\gate\mia-integration"
$backup = Join-Path $HOME ("MIA-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $backup
Copy-Item .\mia_demo.db $backup
Copy-Item .\backend, .\frontend, .\tests -Destination $backup -Recurse
```

Extract the archive into the project root and replace matching source files.
Then:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -v
$env:MIA_DB_PATH = "mia_demo.db"
$env:MIA_ADMIN_API_KEY = "local-dev-key"
$env:MIA_WHISPER_MODEL = "small"
python -m uvicorn backend.app.main:app --reload --port 8001
```

Use the admin key only with fictitious local data. Open http://127.0.0.1:8001/staff and refresh with Ctrl+F5. Existing tables are preserved; initialization adds the two participation tables.

## Staff workflow

1. Open a published activity in Wochenplan, click **Teilnahme**.
2. Select the appropriate resident; choose Geplant, Läuft, Abgeschlossen, Teilnahme abgesagt or Nicht teilgenommen. Only the two planning statuses (Geplant, Teilnahme abgesagt) can be newly recorded before the activity starts. A date-only event can be recorded on or after its date.
3. Save. The dialog displays the person's name, saved status and the latest recorded time. Select a different resident in a shared activity: that person's attendance is independent.
4. Open **Teilnahmeverlauf**, filter by activity date, resident and resulting status; review the old and new statuses. The recorded-at time is displayed in Berlin local time. Each correction is recorded. Re-saving the same state does not create duplicate history.
5. For a test with the resident device, ask the next-activity question. Only planned, upcoming activities are eligible. Daily activity answers label non-planned participation states. An individual's changed participation suppresses their reminder, not other residents' reminders.
6. Editing a published activity returns it to draft. Republishing its new version starts with planned attendance. The old history has its original title/date and is marked as a previous version. Deleting the event removes current attendance but keeps the history. No attendance is inferred from dialogue, elapsed time or reminder acknowledgment.

## API

All three endpoints require the configured administrator key in X-Admin-Key.
- GET /v1/admin/activities/{id}/participation: active eligible residents only, current status, revision and activity version.
- PUT /v1/admin/activities/{id}/participation/{resident_id}: JSON `{"status":"completed","activity_version":2,"expected_revision":0}` (use values from GET; stale versions/revisions return 409).
- GET /v1/admin/participation-history?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD: optional resident_id, status, limit (1–100), offset (>=0). Inclusive date range 1–366 days. Ordered by latest recorded change. History retains an activity snapshot even if the schedule is deleted.

The current state is distinguished from publication (draft/published) and reminder acknowledgment (per-device). Current state and history change atomically. A staff correction is a new history record, not a destructive overwrite of the previous history. Existing rows start with an implicit planned status.

## Known limitations

The prototype uses a shared admin key, so changes identify the generic staff role rather than individual staff members. Do not use real resident information without approved access controls, retention/deletion rules, consent processes and deployment safeguards. The history is not a tamper-proof clinical record. Reminder confirmation is not proof of attendance. Language remains the existing German interface (browser translation can produce inaccurate wording). Actual audio and end-to-end testing on the target Windows equipment remain necessary.
