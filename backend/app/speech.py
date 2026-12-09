"""Local German speech recognition for the MIA prototype."""
import io
import logging
import os
from functools import lru_cache
from threading import Lock

from fastapi import APIRouter, File, Header, HTTPException, UploadFile

router = APIRouter(tags=['Voice'])
logger = logging.getLogger(__name__)
MAX_BYTES = 10 * 1024 * 1024
_lock = Lock()


@lru_cache(maxsize=1)
def get_model():
    from faster_whisper import WhisperModel
    return WhisperModel(os.getenv('MIA_WHISPER_MODEL', 'base'), device='cpu', compute_type='int8')


@router.post('/v1/speech/transcribe')
def transcribe(audio: UploadFile = File(...), x_mia_device_token: str | None = Header(default=None, alias="X-MIA-Device-Token")):
    from .main import require_resident_device
    require_resident_device(x_mia_device_token)
    try:
        data = audio.file.read(MAX_BYTES + 1)
    finally:
        audio.file.close()
    if not data:
        raise HTTPException(422, 'Keine Audiodaten vorhanden.')
    if len(data) > MAX_BYTES:
        raise HTTPException(413, 'Audiodatei ist zu groß (max. 10 MB).')
    try:
        import av
        with av.open(io.BytesIO(data)) as container:
            if not container.streams.audio:
                raise ValueError('No audio stream')
            duration = 0.0
            for frame in container.decode(audio=0):
                duration += frame.samples / frame.sample_rate
                if duration > 60:
                    raise HTTPException(413, 'Audio darf maximal 60 Sekunden dauern.')
            if duration <= 0:
                raise ValueError('Empty audio')
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, 'Audiodatei konnte nicht gelesen werden.') from exc
    try:
        with _lock:
            model = get_model()
            segments, _ = model.transcribe(io.BytesIO(data), language='de', vad_filter=True, beam_size=3)
            text = ' '.join(segment.text.strip() for segment in segments).strip()
    except Exception as exc:
        logger.exception('Speech recognition failed')
        raise HTTPException(503, 'Spracherkennung momentan nicht verfügbar.') from exc
    return {'text': text, 'language': 'de'}
