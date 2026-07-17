from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from config.constants import (
    DATA_DIR,
    DEFAULT_AMBIENT_NOISE_DURATION,
    DEFAULT_CONFIDENCE_THRESHOLD,
    DEFAULT_ENERGY_THRESHOLD,
    DEFAULT_ENABLE_DASHBOARD,
    DEFAULT_FALLBACK_RECOGNITION_ENGINE,
    DEFAULT_GROQ_MODEL,
    DEFAULT_GROQ_TRANSCRIPTION_MODEL,
    DEFAULT_LISTENER_RETRIES,
    DEFAULT_LISTEN_TIMEOUT,
    DEFAULT_MAX_MEMORY_ROWS,
    DEFAULT_MEMORY_LIMIT,
    DEFAULT_MIN_AUDIO_RMS,
    DEFAULT_NON_SPEAKING_DURATION,
    DEFAULT_PAUSE_THRESHOLD,
    DEFAULT_PERSONALITY_MODE,
    DEFAULT_PHRASE_TIME_LIMIT,
    DEFAULT_RATE_LIMIT_POLL_SECONDS,
    DEFAULT_RECOGNITION_ENGINE,
    DEFAULT_ALLOW_DIRECT_COMMANDS,
    DEFAULT_WAKE_FOLLOW_UP_SECONDS,
    LOG_DIR,
    MEMORY_DB_PATH,
    PROJECT_ROOT,
    SAFE_FILE_ROOTS,
)

_ENV_CANDIDATES = (
    PROJECT_ROOT / ".env",
    Path.cwd() / ".env",
)
for env_path in _ENV_CANDIDATES:
    if env_path.exists():
        load_dotenv(env_path, override=True)


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_optional_int(value: str | None) -> int | None:
    if value is None or not value.strip():
        return None
    return int(value)


def _as_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


@dataclass(frozen=True)
class Settings:
    project_root: Path = PROJECT_ROOT
    data_dir: Path = DATA_DIR
    log_dir: Path = LOG_DIR
    memory_db_path: Path = MEMORY_DB_PATH
    groq_api_key: str | None = os.getenv("GROQ_API_KEY")
    groq_model: str = os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL)
    groq_transcription_model: str = os.getenv(
        "GROQ_TRANSCRIPTION_MODEL", DEFAULT_GROQ_TRANSCRIPTION_MODEL
    )
    transcription_language: str = os.getenv("TRANSCRIPTION_LANGUAGE", "en")
    strict_mode: bool = _as_bool(os.getenv("STRICT_MODE"), True)
    confidence_threshold: float = float(
        os.getenv("CONFIDENCE_THRESHOLD", str(DEFAULT_CONFIDENCE_THRESHOLD))
    )
    memory_limit: int = int(os.getenv("MEMORY_LIMIT", str(DEFAULT_MEMORY_LIMIT)))
    max_memory_rows: int = int(os.getenv("MAX_MEMORY_ROWS", str(DEFAULT_MAX_MEMORY_ROWS)))
    personality_mode: str = os.getenv("PERSONALITY_MODE", DEFAULT_PERSONALITY_MODE)
    listener_retries: int = int(os.getenv("LISTENER_RETRIES", str(DEFAULT_LISTENER_RETRIES)))
    listen_timeout: int = int(os.getenv("LISTEN_TIMEOUT", str(DEFAULT_LISTEN_TIMEOUT)))
    phrase_time_limit: int = int(
        os.getenv("PHRASE_TIME_LIMIT", str(DEFAULT_PHRASE_TIME_LIMIT))
    )
    min_audio_rms: int = int(os.getenv("MIN_AUDIO_RMS", str(DEFAULT_MIN_AUDIO_RMS)))
    recognition_engine: str = os.getenv(
        "RECOGNITION_ENGINE", DEFAULT_RECOGNITION_ENGINE
    )
    fallback_recognition_engine: str | None = _as_optional_str(
        os.getenv("FALLBACK_RECOGNITION_ENGINE", DEFAULT_FALLBACK_RECOGNITION_ENGINE)
    )
    ambient_noise_duration: float = float(
        os.getenv("AMBIENT_NOISE_DURATION", str(DEFAULT_AMBIENT_NOISE_DURATION))
    )
    dynamic_energy_threshold: bool = _as_bool(
        os.getenv("DYNAMIC_ENERGY_THRESHOLD"), True
    )
    energy_threshold: int = int(
        os.getenv("ENERGY_THRESHOLD", str(DEFAULT_ENERGY_THRESHOLD))
    )
    pause_threshold: float = float(
        os.getenv("PAUSE_THRESHOLD", str(DEFAULT_PAUSE_THRESHOLD))
    )
    non_speaking_duration: float = float(
        os.getenv("NON_SPEAKING_DURATION", str(DEFAULT_NON_SPEAKING_DURATION))
    )
    microphone_device_index: int | None = _as_optional_int(
        os.getenv("MICROPHONE_DEVICE_INDEX")
    )
    microphone_name_hint: str | None = _as_optional_str(os.getenv("MICROPHONE_NAME_HINT"))
    wake_follow_up_seconds: int = int(
        os.getenv("WAKE_FOLLOW_UP_SECONDS", str(DEFAULT_WAKE_FOLLOW_UP_SECONDS))
    )
    allow_direct_commands: bool = _as_bool(
        os.getenv("ALLOW_DIRECT_COMMANDS"), DEFAULT_ALLOW_DIRECT_COMMANDS
    )
    tts_rate: int = int(os.getenv("TTS_RATE", "185"))
    tts_volume: float = float(os.getenv("TTS_VOLUME", "1.0"))
    safe_file_roots: tuple[Path, ...] = SAFE_FILE_ROOTS
    request_timeout: int = int(os.getenv("GROQ_REQUEST_TIMEOUT", "30"))
    max_file_read_chars: int = int(os.getenv("MAX_FILE_READ_CHARS", "8000"))
    rate_limit_poll_seconds: int = int(
        os.getenv("RATE_LIMIT_POLL_SECONDS", str(DEFAULT_RATE_LIMIT_POLL_SECONDS))
    )
    enable_dashboard: bool = _as_bool(os.getenv("ENABLE_DASHBOARD"), DEFAULT_ENABLE_DASHBOARD)

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
