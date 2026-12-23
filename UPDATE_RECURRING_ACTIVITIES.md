# MIA – recurring activities and priority (23 December 2026)

This is a source-only overlay for the 23 December MIA UI and date update.
Do not start a new project or overwrite the database. The archive contains
no resident records, database files, secrets, audio or speech models.

## Install on your existing Windows project

1. Stop the MIA Uvicorn process you are using (Ctrl+C in its PowerShell window).
   Keep a copy of the current source files or commit those changes first.
2. Open PowerShell in your current project folder and back up the existing database.
   This example uses the database that was previously configured: mia_demo.db.
   If your app uses another filename or location, back up that database instead.

```powershell
cd "D:\Ragini\Digital engg\gate\mia-integration"
$backup = Join-Path $HOME "MIA-backups"
New-Item -ItemType Directory -Force $backup | Out-Null
Copy-Item .\mia_demo.db (Join-Path $backup "mia_demo-before-recurrence-$(Get-Date -Format yyyyMMdd-HHmmss).db")
```

3. Extract the ZIP into the existing project folder. Accept replacing the listed
   files; preserve backend/, frontend/ and tests/. Do not copy source files
   into a nested mia-integration folder. Keep the existing .venv and models.
4. Run automated tests first. No additional libraries are necessary beyond
   the 23 December UI and date update requirements.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -v
```

5. Use the same database, key and speech configuration as previously and start
   the server on **port 8001** so the browser uses the correct local instance.

```powershell
$env:MIA_DB_PATH = "mia_demo.db"
$env:MIA_ADMIN_API_KEY = "local-dev-key"
$env:MIA_WHISPER_MODEL = "small"
python -m uvicorn backend.app.main:app --reload --port 8001
```

The example admin key is only for local synthetic-data testing, not deployment.
Open http://127.0.0.1:8001/staff (Ctrl+F5), sign in with your configured key,
and open http://127.0.0.1:8001 for the resident interface if needed.

## Use the new controls

- Click + Aktivität. Select a resident or Alle Bewohner and enter title, date,
  start time and location.
- Priorität: Normal by default; Hoch (important) or Niedrig.
- Wiederholung: Einmalig, Täglich, Wöchentlich or Monatlich.
  For repeating activities set Wiederholen bis (inclusive).
- The form shows the number of occurrences and the first/last date.
- Save as drafts; then publish all occurrences or publish them individually.
- Filter by priority or look for the series and high/low priority badges.
- Bearbeiten changes only one occurrence and returns a published item to draft
  as before. After editing, publish the individual occurrence again.
- Serie opens options to publish remaining drafts or end the series from the
  selected occurrence's date (not before today).
  Ending removes the future rows, with explicit confirmation; previous dates remain.
  These actions are distinct from editing or deleting a single occurrence.
- A high-priority item is introduced with "Wichtig:" when MIA reads it.
  Time remains the main sort order; priority breaks ties between activities
  with the same start time. Priority does not automatically send a reminder.

Example: create "Musikstunde" for three consecutive days at 10:00, set priority
to Hoch, preview three occurrences, save, then publish. Open each date in the
week plan. Use a valid resident device to ask "Was steht heute auf dem Programm?"
or "Was ist meine nächste Aktivität?" when relevant.

## Technical behavior and boundaries

The SQLite startup migration adds four columns and an index to the existing
activities table, preserving old data and published/draft status. Existing
activities default to normal, non-repeating. A series creates dated activity
rows inside one transaction, allowing individual publication and editing.
Daily and weekly recurrence use local calendar days. Monthly recurrence uses
the original day number, skipping months with no such day (e.g. 31 February).
End dates are inclusive, and at most 365 days after the start (366 daily rows).
No indefinite recurrence, bulk rescheduling, series-wide field edits,
automatic reminders, completion/history tracking, or deployment staff account
system has been implemented in this update. Future cancellation currently
deletes those rows and records a batch audit event; it is not undoable.
Only use synthetic data for this local prototype.

## Verification

- 55 tests passed (41 previous tests and 14 new cases) in Linux Python 3.12.
- New tests cover daily, weekly, monthly, leap year and DST calendar dates,
  invalid inputs, publishing and resident isolation, priority order and voice
  text, editing a single occurrence, duplicate date conflicts, future series
  cancellation, and idempotent migration of an existing database.
- Real headless Chromium smoke test: recurrence form/count, batch publication,
  priority filter, edit one occurrence, future cancellation, mobile width,
  no uncaught JavaScript errors.
- Existing startup deprecation warnings remain. Run the tests on your Windows
  computer, and use your existing microphone and audio setup for end-to-end voice
  testing. Offline audio engines were not retested in this update.
