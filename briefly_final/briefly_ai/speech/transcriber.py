"""WAV validation and Gemini audio transcription."""
from __future__ import annotations

import io
import wave
from typing import Optional

from briefly_ai.config import AIConfig
from briefly_ai.exceptions import AudioError
from briefly_ai.llm.client import LLMClient
from briefly_ai.prompts import load_prompt


class Transcriber:
    def __init__(self, llm: LLMClient, config: Optional[AIConfig] = None):
        self.llm = llm
        self.config = config or AIConfig.from_env()

    def transcribe(self, audio_wav_bytes: bytes) -> str:
        if not audio_wav_bytes:
            return ""
        if len(audio_wav_bytes) > self.config.max_audio_bytes:
            raise AudioError("Voice recording is too large (max 2 MB / 60 seconds).")

        # Validate WAV header & duration safely (pure stdlib wave module, Python 3.12 safe)
        try:
            with wave.open(io.BytesIO(audio_wav_bytes), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate() or 1
                duration = frames / float(rate)
                if duration > self.config.max_audio_seconds:
                    raise AudioError(
                        f"Voice recording is {int(duration)}s; please keep it under {self.config.max_audio_seconds}s."
                    )
                if duration < 0.2:
                    return ""
        except AudioError:
            raise
        except Exception as exc:
            raise AudioError("Could not read this audio recording. Please record again as WAV.") from exc

        prompt = load_prompt("transcribe")
        text, _ = self.llm.transcribe_audio(audio_wav_bytes, prompt, mime_type="audio/wav")
        cleaned = (text or "").strip()
        if cleaned.lower() in ("", "[silence]", "(silence)", "none", "no speech"):
            return ""
        return cleaned
