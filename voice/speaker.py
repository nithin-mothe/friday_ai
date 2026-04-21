from __future__ import annotations

import re
import threading
import time

import pyttsx3

from config.settings import settings
from utils.logger import get_logger


logger = get_logger()


class Speaker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engine = None
        self._sapi_voice = None
        self._sapi_xml_flag = 8
        self._backend = "silent"
        try:
            import win32com.client  # type: ignore

            self._sapi_voice = win32com.client.Dispatch("SAPI.SpVoice")
            self._select_preferred_voice(self._sapi_voice)
            self._sapi_voice.Rate = -2
            self._sapi_voice.Volume = int(max(0, min(100, settings.tts_volume * 100)))
            self._backend = "sapi"
        except Exception:
            logger.exception("SAPI voice initialization failed.")
        try:
            self._engine = pyttsx3.init()
            self._engine.setProperty("rate", settings.tts_rate)
            self._engine.setProperty("volume", settings.tts_volume)
            if self._backend == "silent":
                self._backend = "pyttsx3"
        except Exception:
            logger.exception("Text-to-speech initialization failed.")
        logger.info("Speaker initialized with backend=%s", self._backend)

    def speak(self, text: str) -> None:
        if not text.strip():
            return
        with self._lock:
            logger.info("FRIDAY response: %s", text)
            if self._sapi_voice is not None:
                try:
                    for chunk in self._chunk_text(text):
                        self._sapi_voice.Speak(chunk)
                        time.sleep(0.08)
                    return
                except Exception:
                    logger.exception("SAPI voice output failed.")
            if self._engine is not None:
                try:
                    for chunk in self._chunk_text(text):
                        self._engine.say(chunk)
                        self._engine.runAndWait()
                        time.sleep(0.08)
                    time.sleep(0.2)
                    return
                except Exception:
                    logger.exception("pyttsx3 voice output failed.")

    def _select_preferred_voice(self, sapi_voice: object) -> None:
        try:
            voices = sapi_voice.GetVoices()
            preferred_names = ("zira", "aria", "jenny", "guy", "david")
            for preferred in preferred_names:
                for index in range(voices.Count):
                    token = voices.Item(index)
                    description = token.GetDescription().lower()
                    if preferred in description:
                        sapi_voice.Voice = token
                        logger.info("Selected SAPI voice: %s", token.GetDescription())
                        return
        except Exception:
            logger.exception("Failed to select preferred SAPI voice.")

    def _chunk_text(self, text: str) -> list[str]:
        cleaned = re.sub(r"\s+", " ", text).strip()
        if len(cleaned) <= 180:
            return [cleaned]

        chunks: list[str] = []
        current = ""
        parts = re.split(r"(?<=[.!?])\s+", cleaned)
        for part in parts:
            if not current:
                current = part
                continue
            if len(current) + len(part) + 1 <= 180:
                current = f"{current} {part}"
            else:
                chunks.append(current)
                current = part
        if current:
            chunks.append(current)
        return chunks
