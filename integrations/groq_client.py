from __future__ import annotations

import time
from typing import Any

import requests

from config.settings import settings
from utils.helpers import extract_json_object
from utils.logger import get_logger


logger = get_logger()


class GroqClient:
    BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
    AUDIO_TRANSCRIPTIONS_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key or settings.groq_api_key
        self.model = model or settings.groq_model
        self.session = requests.Session()
        if not self.api_key:
            raise ValueError(
                "GROQ_API_KEY is missing. Set it as an environment variable before running FRIDAY."
            )

    def infer_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        response = self._post_with_retries(
            url=self.BASE_URL,
            headers=headers,
            json=payload,
            timeout=settings.request_timeout,
            error_label="Groq intent request failed",
        )

        try:
            body = response.json()
        except ValueError as exc:
            logger.exception("Groq returned a non-JSON response: %s", response.text)
            raise ValueError("Groq returned a non-JSON response.") from exc

        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            logger.exception("Unexpected Groq response format: %s", body)
            raise ValueError("Groq response did not contain a valid message.") from exc

        parsed = extract_json_object(content)
        logger.info("Groq intent payload parsed successfully.")
        return parsed

    def complete_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        max_tokens: int = 120,
    ) -> str:
        payload = {
            "model": self.model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        response = self._post_with_retries(
            url=self.BASE_URL,
            headers=headers,
            json=payload,
            timeout=settings.request_timeout,
            error_label="Groq text completion request failed",
        )

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            logger.exception("Unexpected Groq text completion response: %s", response.text)
            raise ValueError("Groq text completion returned an invalid response.") from exc

        text = str(content).strip()
        if not text:
            raise ValueError("Groq text completion returned empty text.")
        return text

    def transcribe_audio(
        self,
        *,
        wav_bytes: bytes,
        filename: str = "friday_input.wav",
        language: str | None = None,
        prompt: str | None = None,
    ) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
        }
        data = {
            "model": settings.groq_transcription_model,
            "response_format": "json",
            "temperature": "0",
        }
        if language:
            data["language"] = language
        if prompt:
            data["prompt"] = prompt

        files = {
            "file": (filename, wav_bytes, "audio/wav"),
        }

        attempts = 3
        for attempt in range(1, attempts + 1):
            try:
                response = self.session.post(
                    self.AUDIO_TRANSCRIPTIONS_URL,
                    headers=headers,
                    data=data,
                    files=files,
                    timeout=max(settings.request_timeout, 60),
                )
                response.raise_for_status()
                body = response.json()
                text = str(body.get("text", "")).strip()
                if not text:
                    logger.error("Groq transcription response missing text: %s", body)
                    raise ValueError("Groq transcription response did not include text.")
                logger.info("Groq transcription completed successfully.")
                return text
            except (requests.RequestException, ValueError) as exc:
                logger.warning(
                    "Groq transcription attempt %s/%s failed: %s",
                    attempt,
                    attempts,
                    exc,
                )
                if attempt < attempts:
                    time.sleep(1.2 * attempt)
        raise RuntimeError("Groq transcription failed after multiple attempts.")

    def _post_with_retries(
        self,
        *,
        url: str,
        headers: dict[str, str],
        timeout: int,
        error_label: str,
        json: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
    ) -> requests.Response:
        attempts = 3
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                response = self.session.post(
                    url,
                    headers=headers,
                    json=json,
                    data=data,
                    files=files,
                    timeout=timeout,
                )
                response.raise_for_status()
                return response
            except requests.RequestException as exc:
                last_error = exc
                logger.warning("%s attempt %s/%s: %s", error_label, attempt, attempts, exc)
                if attempt < attempts:
                    time.sleep(1.4 * attempt)
        logger.exception(error_label)
        raise RuntimeError(f"{error_label}. Check connectivity and Groq service availability.") from last_error
