# MIA Voice Assistant

MIA is a German, voice-first assistant for residents of care homes. It provides
published activity and meal information and directs help or health requests to
care staff.

## Run locally

```powershell
py -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn backend.app.main:app --reload
```

Open <http://127.0.0.1:8000>. The staff page is
<http://127.0.0.1:8000/staff>.

Set `MIA_ADMIN_API_KEY` to protect staff API requests. For local demo data, no
API key is required when the environment variable is empty.

## Tests

```powershell
python -m pytest
```

