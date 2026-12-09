
"""Authenticated local German speech synthesis."""

import io
import logging
import os
import subprocess
import tempfile
import wave
from functools import lru_cache
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, Field

router = APIRouter(tags=["Voice"])
logger = logging.getLogger(__name__)
_lock = Lock()

MODEL = (
    Path(__file__).resolve().parents[1]
    / "models"
    / "piper"
    / "de_DE-thorsten-medium.onnx"
)


class SpeechInput(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


# Primary speech engine
@lru_cache(maxsize=1)
def get_voice():
    from piper import PiperVoice

    return PiperVoice.load(str(MODEL))


def synthesize_piper(text: str) -> bytes:
    buffer = io.BytesIO()

    voice = get_voice()

    with wave.open(buffer, "wb") as wav:
        voice.synthesize_wav(text, wav)

    return buffer.getvalue()


# Windows offline fallback
def synthesize_windows(text: str) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Windows TTS is not available.")

    with tempfile.TemporaryDirectory() as directory:
        audio_path = Path(directory) / "speech.wav"
        text_path = Path(directory) / "speech.txt"

        text_path.write_text(text, encoding="utf-8")

        script = """
        $ErrorActionPreference = 'Stop'

        Add-Type -AssemblyName System.Speech

        $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer

        try {
            $voice = $synth.GetInstalledVoices() |
                Where-Object {
                    $_.Enabled -and
                    $_.VoiceInfo.Culture.Name -eq 'de-DE'
                } |
                Select-Object -First 1

            if (-not $voice) {
                throw 'No German voice installed.'
            }

            $synth.SelectVoice($voice.VoiceInfo.Name)

            $text = [System.IO.File]::ReadAllText(
                $env:MIA_TTS_TEXT,
                [System.Text.Encoding]::UTF8
            )

            $synth.SetOutputToWaveFile($env:MIA_TTS_AUDIO)
            $synth.Speak($text)
        }
        finally {
            $synth.Dispose()
        }
        """

        environment = os.environ.copy()
        environment["MIA_TTS_TEXT"] = str(text_path)
        environment["MIA_TTS_AUDIO"] = str(audio_path)

        subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            env=environment,
            capture_output=True,
            check=True,
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

        return audio_path.read_bytes()


# Automatic engine selection
def synthesize_local(text: str) -> tuple[bytes, str]:
    try:
        audio = synthesize_piper(text)
        logger.info("Speech synthesis engine: Piper")
        return audio, "piper"

    except Exception as exc:
        logger.warning(
            "Piper unavailable (%s). Trying Windows TTS.",
            type(exc).__name__,
        )

    audio = synthesize_windows(text)
    logger.info("Speech synthesis engine: Windows")
    return audio, "windows"


# Authenticated speech endpoint
@router.post(
    "/v1/speech/synthesize",
    response_class=Response,
    responses={200: {"content": {"audio/wav": {}}}},
)
def synthesize(
    item: SpeechInput,
    x_mia_device_token: str | None = Header(
        default=None,
        alias="X-MIA-Device-Token",
    ),
):
    from .main import require_resident_device

    require_resident_device(x_mia_device_token)

    if not item.text.strip():
        raise HTTPException(422, "Kein Text vorhanden.")

    try:
        with _lock:
            audio, engine = synthesize_local(item.text)

        return Response(
            audio,
            media_type="audio/wav",
            headers={
                "Cache-Control": "no-store",
                "X-MIA-TTS-Engine": engine,
            },
        )

    except Exception as exc:
        logger.error(
            "Local speech synthesis failed: %s",
            type(exc).__name__,
        )

        raise HTTPException(
            503,
            "Sprachausgabe momentan nicht verfügbar.",
        ) from exc
