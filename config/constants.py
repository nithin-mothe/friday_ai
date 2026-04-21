from __future__ import annotations

import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    PROJECT_ROOT = Path(sys.executable).resolve().parent
else:
    PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
LOG_DIR = DATA_DIR / "logs"
MEMORY_DB_PATH = DATA_DIR / "memory.db"

DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"
DEFAULT_GROQ_TRANSCRIPTION_MODEL = "whisper-large-v3-turbo"
DEFAULT_PERSONALITY_MODE = "normal"
DEFAULT_MEMORY_LIMIT = 12
DEFAULT_MAX_MEMORY_ROWS = 200
DEFAULT_CONFIDENCE_THRESHOLD = 0.8

DEFAULT_LISTENER_RETRIES = 2
DEFAULT_LISTEN_TIMEOUT = 10
DEFAULT_PHRASE_TIME_LIMIT = 8
DEFAULT_RECOGNITION_ENGINE = "groq"
DEFAULT_AMBIENT_NOISE_DURATION = 0.8
DEFAULT_ENERGY_THRESHOLD = 180
DEFAULT_PAUSE_THRESHOLD = 1.0
DEFAULT_NON_SPEAKING_DURATION = 0.5
DEFAULT_WAKE_FOLLOW_UP_SECONDS = 8
DEFAULT_ALLOW_DIRECT_COMMANDS = True
DEFAULT_MIN_AUDIO_RMS = 70

WAKE_WORDS = (
    "hey friday",
    "hello friday",
    "friday",
)

SUPPORTED_INTENTS = (
    "open_app",
    "search_google",
    "play_youtube",
    "system_info",
    "create_file",
    "read_file",
    "delete_file",
    "set_volume",
    "change_brightness",
    "shutdown",
    "restart",
    "cancel_action",
    "conversation",
    "clarification",
    "unknown",
)

APP_ALIASES = {
    "chrome": ["chrome", "google chrome", "browser"],
    "vscode": ["vs code", "visual studio code", "code", "vscode"],
    "explorer": ["file explorer", "explorer", "files"],
}

INTENT_REQUIRED_FIELDS = {
    "open_app": ("target",),
    "search_google": ("query",),
    "play_youtube": ("query",),
    "create_file": ("path",),
    "read_file": ("path",),
    "delete_file": ("path",),
    "set_volume": ("value",),
    "change_brightness": ("value",),
}

SAFE_FILE_ROOTS = (
    Path.home() / "Desktop",
    Path.home() / "Documents",
    Path.home() / "Downloads",
    PROJECT_ROOT,
)

DANGEROUS_INTENTS = {"shutdown", "restart", "delete_file"}
