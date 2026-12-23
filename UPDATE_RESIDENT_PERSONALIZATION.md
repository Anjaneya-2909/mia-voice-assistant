# MIA – Resident personalization

Incremental update for the December 23 participation/history version. The four resident preference fields already exist, so no database migration or additional dependencies are required. No database, tokens, resident data, or model files are included in this archive.

## What changed

- Existing device authentication determines whose approved preferences MIA uses. The device API now includes the stored name, language, rate and volume, plus the effective language and whether the requested language is supported. It does not expose full names, age, room, notes or emergency contact details.
- A personalized greeting uses only the explicitly entered preferred name. Successful activity, next-activity, meal and date answers use that name. Emergency/help messages remain direct and unchanged. Repeat plays the previous answer without adding another greeting.
- Existing resident-specific published schedule and participation protections remain in place.
- Staff profile volume and speech pace are applied on startup, device setup and whenever the profile changes. Dialogue responses and existing 10-second reminder requests carry the current authenticated preferences, avoiding an extra polling endpoint. A profile change should reach an open resident page within one polling cycle under normal connection conditions, or on the next answer.
- The volume and slower-speech controls are temporary local adjustments: unchanged polling results do not overwrite them. A staff change to the corresponding setting resets it, as does reloading or assigning a device. Stored staff defaults persist in SQLite. Old browser-saved volume values are ignored.
- Audio volume and speed are applied by the browser's audio player for both answers and reminders (including repeat). The synthesized WAV itself is not altered. The interface displays the current speech rate and volume. This does not change overall system volume.
- The staff form explains the valid ranges. German is the only effective voice language in this prototype. English and Turkish preferences can still be stored, but are explicitly marked as not yet available. An unsupported preference shows an informational notice on the resident screen; German speech and dialogue are retained. The existing German Whisper/Piper/Windows TTS configuration is unchanged. Other languages require approved translations of the dialogue and schedule information, suitable voice models, speech recognition configuration and end-to-end testing.

## Windows installation

Stop the running server (Ctrl+C). From the existing project folder, make a backup before extracting the source update:

```powershell
cd "D:\Ragini\Digital engg\gate\mia-integration"
$backup = Join-Path $HOME ("MIA-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $backup
Copy-Item .\mia_demo.db $backup
Copy-Item .\backend, .\frontend, .\tests -Destination $backup -Recurse
```

Extract the archive into that project root, replacing matching source files only. Keep the existing database, virtual environment, secrets and models.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -v
$env:MIA_DB_PATH = "mia_demo.db"
$env:MIA_ADMIN_API_KEY = "local-dev-key"
$env:MIA_WHISPER_MODEL = "small"
python -m uvicorn backend.app.main:app --reload --port 8001
```

Expected test result on the supplied previous code: **75 passed**. Refresh the staff and resident pages using Ctrl+F5.

## Demo test

1. Staff view: edit the fictional resident Erika assigned to the current device. Keep German, set preferred name to Erika, speech pace to 0.8, volume to 40. Save.
2. Resident view: confirm the default volume is 40% and speech pace is 0.8×. Wait up to one polling cycle or reload. Ask today's schedule or menu and check the response uses Erika's name. Listen to the speech.
3. Press + to increase the volume and the slower-speech button. Confirm the values change temporarily and are not overwritten on an unchanged poll.
4. Edit Erika's default volume again in staff view (e.g. 60). Confirm it automatically applies in the resident view. Reload and verify the saved default persists.
5. Test a second fictional resident using a different device token or separate browser profile. Confirm the other resident's settings and schedule are independent. Changing device setup in a single browser resets the previous resident's local adjustments.
6. Optional: choose English or Turkish as a preferred language and confirm the notice honestly states German is still the operative language. Restore German after the test.

## Verification and limitations

75 automated tests passed in the development environment. A browser test with a mock silent WAV verified default settings, temporary overrides, audio playback rate and volume, live profile changes, refresh persistence, second-resident device setup and mobile width. Actual German model quality, microphone recognition, audible volume and timing on the target Windows equipment still require a manual check. Individual staff login, consent, data-retention and access safeguards remain separate requirements. Use fictitious data only in the prototype.
