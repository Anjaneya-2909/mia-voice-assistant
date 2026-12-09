"""Authenticated local German speech synthesis."""
import io
import logging
import wave
from functools import lru_cache
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, Field

router = APIRouter(tags=["Voice"])
logger = logging.getLogger(__name__)
_lock = Lock()
MODEL = Path(__file__).resolve().parents[1] / "models" / "piper" / "de_DE-thorsten-medium.onnx"

class SpeechInput(BaseModel):
    text: str = Field(min_length=1, max_length=4000)

@lru_cache(maxsize=1)
def get_voice():
    from piper import PiperVoice
    return PiperVoice.load(str(MODEL))

@router.post("/v1/speech/synthesize", response_class=Response, responses={200: {"content": {"audio/wav": {}}}})
def synthesize(item: SpeechInput, x_mia_device_token: str | None = Header(default=None, alias="X-MIA-Device-Token")):
    from .main import require_resident_device
    require_resident_device(x_mia_device_token)
    if not item.text.strip():
        raise HTTPException(422, "Kein Text vorhanden.")
    try:
        buffer = io.BytesIO()
        with _lock:
            voice = get_voice()
            with wave.open(buffer, "wb") as wav:
                voice.synthesize_wav(item.text, wav)
        return Response(buffer.getvalue(), media_type="audio/wav", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        logger.error("Local speech synthesis failed: %s", type(exc).__name__)
        raise HTTPException(503, "Sprachausgabe momentan nicht verfügbar.") from exc
