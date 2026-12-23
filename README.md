# MIA Voice Assistant

MIA – Mein interaktiver Alltagsbegleiter – is a German-first, voice-based assistant designed to support older adults in care homes with daily orientation, activities and meal information.

MIA provides deterministic responses based on published schedule records. It supports everyday orientation but does not replace human interaction, professional care or emergency services.

## Current implementation

### Resident interface

- German voice-based interaction.
- Local speech recognition using Faster-Whisper.
- Local speech synthesis using Piper, with Windows TTS as a fallback.
- Push-to-talk interaction without continuous microphone monitoring.
- Daily activity and meal information.
- Today, tomorrow and other supported date queries.
- Morning, afternoon and evening schedule filtering.
- Next upcoming activity queries.
- Context-aware follow-up questions.
- Repeat and stop functionality.
- Adjustable volume and speech playback speed; device setup loads the assigned resident's approved preferred name, base speech rate and initial volume. German remains the only supported dialogue and speech language.
- Quick question buttons (today's plan, next activity, meal plan, repeat), retained readable answers, and a visible stop-playback control.
- Device access codes are verified before the resident interface confirms setup.
- Safety responses directing residents to care staff or the call bell.
- Resident-specific information access through assigned device tokens.

### Staff interface

- Resident profile creation, editing, search and deactivation.
- Device assignment using randomly generated access tokens.
- Responsive staff dashboard with one weekly activity and meal calendar, selectable days and week-wide filtering.
- Explicit administrator-key connection and logout (key kept in memory, not browser storage).
- Previous and next week navigation.
- Shared activities for all residents.
- Individual activities for specific residents.
- Creation, editing and deletion of activities and meals.
- Draft and published content management.
- Search and status filters within the selected day or week; modal forms, validation and confirmation feedback.
- Confirmation dialogs for important operations.

Editing published schedule entries returns them to draft status. Staff must publish the updated entries before residents can access them.

## Technical architecture

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Database | SQLite |
| Frontend | HTML, CSS, JavaScript |
| Speech recognition | Faster-Whisper |
| Primary speech synthesis | Piper |
| Fallback speech synthesis | Windows System.Speech |
| Dialogue management | Rule-based intent recognition |
| Session management | Device-scoped in-memory sessions |
| Automated testing | Pytest |

## Local installation

Python 3.11 is recommended. The current development environment uses Python 3.11.9.

Run the following commands from the repository root in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### Speech recognition setup

The recommended speech recognition model for the current prototype is Faster-Whisper small.

```powershell
$env:HF_HUB_DISABLE_XET = "1"

python -c "from faster_whisper import WhisperModel; model = WhisperModel('small', device='cpu', compute_type='int8'); print('Whisper model ready')"
```

An internet connection is required for the initial model download. Subsequent recognition can operate locally using the cached model.

### Piper speech synthesis setup

The prototype uses the German Thorsten medium voice.

Download the following model files from the Piper voice repository:

- `de_DE-thorsten-medium.onnx`
- `de_DE-thorsten-medium.onnx.json`

Voice repository:

https://huggingface.co/rhasspy/piper-voices/tree/main/de/de_DE/thorsten/medium

Place both files in:

```text
backend/models/piper/
```

The model files are intentionally excluded from Git.

On Windows, if Piper cannot initialize or synthesize speech, the backend attempts to use an installed German Windows System.Speech voice.

Windows Application Control may prevent Piper's native speech components from loading. Disabling operating-system security features is not required for the fallback.

## Synthetic demonstration dataset

The repository includes fictional demonstration data:

| Data | Records |
|---|---:|
| Resident profiles | 3 |
| Activities | 38 |
| Meal entries | 14 |
| Dialogue examples | 8 |

The dataset includes shared and individual activities, resident preferences and weekly meal schedules.

To initialize the demonstration database:

```powershell
$env:MIA_DB_PATH = "mia_demo.db"
python -m backend.app.seed
```

The seed process imports the schedule into the current calendar week and prevents duplicate imports of the same records.

To inspect the database:

```powershell
python -m backend.app.inspect_db
```

The database remains local and is excluded from Git.

## Running MIA

Configure the environment variables in the same PowerShell window:

```powershell
$env:HF_HUB_DISABLE_XET = "1"
$env:MIA_DB_PATH = "mia_demo.db"
$env:MIA_ADMIN_API_KEY = "local-dev-key"
$env:MIA_WHISPER_MODEL = "small"

python -m uvicorn backend.app.main:app --reload
```

The example admin key is intended for local development only. Replace it with a strong secret for any non-local environment.

Open:

- Resident interface: http://127.0.0.1:8000
- Staff interface: http://127.0.0.1:8000/staff
- API documentation: http://127.0.0.1:8000/docs

Enter the configured admin key on the staff page.

### Assign a resident device

1. Open the staff interface.
2. Select an existing resident or create a new profile.
3. Select **Gerät zuweisen**.
4. Copy the generated device access code.
5. Open the resident interface.
6. Enter the code under **Gerät durch Pflegepersonal einrichten**.

Published shared activities are available to all authenticated residents. Individual activities are restricted to the assigned resident. Published meals are facility-wide.

## Example voice interactions

- Was steht heute auf dem Programm?
- Was gibt es heute zum Mittagessen?
- Was ist morgen geplant?
- Was kann ich heute Nachmittag machen?
- Was ist meine nächste Aktivität?
- Und danach?
- Und morgen?
- Kannst du das bitte wiederholen?
- Stopp!
- Ich brauche Hilfe.

MIA does not invent missing schedule information or claim to contact care staff.

## Privacy and safety

- Speech processing is performed locally using the configured speech engines.
- Resident requests require an assigned device token.
- Device tokens are stored as hashes in the backend.
- Dialogue sessions are scoped to individual devices.
- Draft schedule entries are not available to residents.
- All administrator endpoints require a configured administrator key, including resident and device management. Missing configuration returns HTTP 503.
- Database files, local credentials, recorded audio, speech models and private research records must not be committed.
- Only fictional demonstration data should be used during prototype development.

The current implementation is a research prototype and has not undergone a comprehensive security or GDPR compliance assessment.

## Testing

Run the automated tests:

```powershell
python -m pytest -v
```

Development checkpoint (historical manual results): 9 December 2026. A separate 23 December 2026 update adds a responsive interface and Berlin-local date handling; see UPDATE_2026-12-23.md for the new verification.

- Automated tests: 36 passed.
- Staff interface verification: 10 of 10 scenarios passed.
- Resident manual testing: 34 scenarios.
- Resident privacy and isolation testing: 6 of 6 scenarios passed.

Resident manual testing results:

| Category | Passed | Partial | Failed | Unverified |
|---|---:|---:|---:|---:|
| Daily orientation | 5 | 1 | 0 | 0 |
| Dialogue and context | 6 | 2 | 1 | 0 |
| Safety | 3 | 1 | 1 | 0 |
| Accessibility | 4 | 3 | 0 | 1 |
| Privacy | 6 | 0 | 0 | 0 |
| Total | 24 | 7 | 2 | 1 |

These are exploratory prototype tests, not statistically representative accuracy measurements.

## Known limitations and next steps

- German speech recognition remains sensitive to pronunciation and recording conditions.
- Repeat requests and some safety-related spoken questions require further recognition improvements.
- MIA cannot contact care staff or provide emergency assistance.
- Piper compatibility depends on the operating system and security configuration.
- Speech recognition latency and resource consumption have not been systematically benchmarked.
- Preferred name, base speech rate and initial volume are used in the resident interface. Existing local volume choices are retained until a different device code is saved. Multilingual dialogue, language-specific speech, and broader personalization are not implemented.
- Interest-based recommendations and motivational interactions require further development.
- Recurring activities, priorities, reminders, completion tracking and activity history are not yet implemented.
- Dialogue sessions are stored in memory and are lost when the backend restarts.
- Previously generated responses may remain in session memory after schedule changes.
- Staff authentication requires further development, including individual accounts and role-based access control.
- Administrator-key authentication is required on all management routes; individual staff accounts, roles, secure sessions and deployment protection remain pending.
- SQLite data is not encrypted at rest.
- Device tokens are stored in browser local storage. HTTPS and additional deployment safeguards are required outside localhost.

## Project context

MIA is developed as part of the GATE project at Bauhaus-Universität Weimar in collaboration with UX2B Jena.

The current objective is to develop and evaluate an accessible, privacy-conscious voice assistant prototype for everyday support in care homes.

### Date handling

Schedule dates and current time use Europe/Berlin; install tzdata on Windows via requirements.txt. Date-only navigation does not depend on the browser timezone. The dialogue understands relative dates, numeric dates and common day/month expressions (e.g. 24. Dezember and ersten Januar 2027). A general next-activity question checks future published timed activities if none remain today; a specified date or time period remains restricted. The numeric date input follows browser locale.
