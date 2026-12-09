
from unittest.mock import patch

import pytest

from backend.app.tts import synthesize_local


def test_piper_is_preferred():
    with patch(
        "backend.app.tts.synthesize_piper",
        return_value=b"piper_audio",
    ), patch(
        "backend.app.tts.synthesize_windows"
    ) as windows:

        audio, engine = synthesize_local("Guten Morgen")

        assert audio == b"piper_audio"
        assert engine == "piper"
        windows.assert_not_called()


def test_windows_fallback():
    with patch(
        "backend.app.tts.synthesize_piper",
        side_effect=ImportError("Piper blocked"),
    ), patch(
        "backend.app.tts.synthesize_windows",
        return_value=b"windows_audio",
    ):

        audio, engine = synthesize_local("Guten Morgen")

        assert audio == b"windows_audio"
        assert engine == "windows"


def test_both_engines_unavailable():
    with patch(
        "backend.app.tts.synthesize_piper",
        side_effect=ImportError("Piper blocked"),
    ), patch(
        "backend.app.tts.synthesize_windows",
        side_effect=RuntimeError("Windows TTS unavailable"),
    ):

        with pytest.raises(RuntimeError):
            synthesize_local("Guten Morgen")
