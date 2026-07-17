from __future__ import annotations

import time
from typing import Any

import requests

from config.settings import settings
from utils.helpers import extract_json_object
from utils.logger import get_logger


logger = get_logger()

DEPRECATED_MODEL_REPLACEMENTS = {
    "llama-3.1-70b-versatile": "llama-3.3-70b-versatile",
    "llama-3.1-70b-specdec": "llama-3.3-70b-specdec",
}


class GroqClient:
    BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
    AUDIO_TRANSCRIPTIONS_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key or settings.groq_api_key
        self.requested_model = model or settings.groq_model
        self.model = self._resolve_model(self.requested_model)
        self.session = requests.Session()
        self.rate_limited_until = 0.0
        self.last_error_message: str | None = None
        self.organization_restricted = False
        if not self.api_key:
            raise ValueError(
                "GROQ_API_KEY is missing. Set it as an environment variable before running FRIDAY."
            )

    def _resolve_model(self, model: str) -> str:
        replacement = DEPRECATED_MODEL_REPLACEMENTS.get(model)
        if replacement:
            logger.warning(
                "Groq model %s is deprecated; using %s for live requests.",
                model,
                replacement,
            )
            return replacement
        return model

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
                self._raise_if_rate_limited()
                response = self.session.post(
                    self.AUDIO_TRANSCRIPTIONS_URL,
                    headers=headers,
                    data=data,
                    files=files,
                    timeout=max(settings.request_timeout, 60),
                )
                if response.status_code == 429:
                    self._mark_rate_limited(response)
                    raise RuntimeError(self._rate_limit_message("Groq transcription request failed"))
                if response.status_code >= 400:
                    self._record_error_response(response)
                    raise RuntimeError(self._service_error_message("Groq transcription request failed"))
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
            except RuntimeError:
                raise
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
        self._raise_if_rate_limited()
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
                if response.status_code == 429:
                    self._mark_rate_limited(response)
                    raise RuntimeError(self._rate_limit_message(error_label))
                if response.status_code >= 400:
                    self._record_error_response(response)
                    raise RuntimeError(self._service_error_message(error_label))
                response.raise_for_status()
                return response
            except requests.RequestException as exc:
                last_error = exc
                logger.warning("%s attempt %s/%s: %s", error_label, attempt, attempts, exc)
                if attempt < attempts:
                    time.sleep(1.4 * attempt)
            except RuntimeError:
                raise
        logger.exception(error_label)
        raise RuntimeError(f"{error_label}. Check connectivity and Groq service availability.") from last_error

    def _record_error_response(self, response: requests.Response) -> None:
        message = f"HTTP {response.status_code}"
        try:
            body = response.json()
            error = body.get("error") if isinstance(body, dict) else None
            if isinstance(error, dict):
                message = str(error.get("message") or message)
                code = str(error.get("code") or "")
                if code == "organization_restricted" or "organization has been restricted" in message.lower():
                    self.organization_restricted = True
            else:
                message = response.text[:500] or message
        except ValueError:
            message = response.text[:500] or message
        self.last_error_message = message
        logger.error("Groq API rejected request: status=%s message=%s", response.status_code, message)

    def _service_error_message(self, error_label: str) -> str:
        if self.organization_restricted:
            return (
                f"{error_label}. Groq says this API organization is restricted. "
                "Create or use an unrestricted Groq key, then update GROQ_API_KEY in .env."
            )
        if self.last_error_message:
            return f"{error_label}. Groq error: {self.last_error_message}"
        return f"{error_label}. Check Groq service availability."

    def _raise_if_rate_limited(self) -> None:
        if self.rate_limited_until <= time.time():
            return
        remaining = self.rate_limit_remaining_seconds()
        raise RuntimeError(f"Groq is temporarily rate limited. Try again in about {remaining} seconds.")

    def _mark_rate_limited(self, response: requests.Response) -> None:
        retry_after = response.headers.get("Retry-After", "").strip()
        try:
            wait_seconds = max(15, int(float(retry_after)))
        except ValueError:
            wait_seconds = 20
        self.rate_limited_until = max(self.rate_limited_until, time.time() + wait_seconds)
        logger.warning("Groq rate limit detected. Cooling down requests for %s seconds.", wait_seconds)

    def _rate_limit_message(self, error_label: str) -> str:
        remaining = self.rate_limit_remaining_seconds()
        return f"{error_label}. Groq is temporarily rate limited for about {remaining} seconds."

    def is_rate_limited(self) -> bool:
        return self.rate_limited_until > time.time()

    def rate_limit_remaining_seconds(self) -> int:
        return max(1, int(self.rate_limited_until - time.time()))
