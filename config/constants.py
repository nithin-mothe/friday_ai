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
DEFAULT_FALLBACK_RECOGNITION_ENGINE = "google"
DEFAULT_AMBIENT_NOISE_DURATION = 0.8
DEFAULT_ENERGY_THRESHOLD = 180
DEFAULT_PAUSE_THRESHOLD = 1.0
DEFAULT_NON_SPEAKING_DURATION = 0.5
DEFAULT_WAKE_FOLLOW_UP_SECONDS = 8
DEFAULT_ALLOW_DIRECT_COMMANDS = True
DEFAULT_MIN_AUDIO_RMS = 70
DEFAULT_RATE_LIMIT_POLL_SECONDS = 5
DEFAULT_ENABLE_DASHBOARD = True

WAKE_WORDS = (
    "hey friday",
    "hello friday",
    "friday",
)

SUPPORTED_APPS = (
    "chrome",
    "vscode",
    "explorer",
    "notepad",
)

SUPPORTED_YOUTUBE_CONTROLS = (
    "pause",
    "resume",
    "next",
    "previous",
    "forward",
    "backward",
)

SUPPORTED_INTENTS = (
    "open_app",
    "open_youtube",
    "open_file",
    "close_app",
    "switch_app",
    "list_running_apps",
    "search_google",
    "play_youtube",
    "youtube_control",
    "youtube_control_next",
    "youtube_play_another",
    "system_info",
    "top_ram_app",
    "create_file",
    "read_file",
    "locate_file",
    "delete_file",
    "find_file",
    "open_last_downloaded_file",
    "set_volume",
    "change_brightness",
    "add_reminder",
    "list_reminders",
    "send_whatsapp_message",
    "reply_whatsapp_message",
    "set_whatsapp_auto_reply",
    "shutdown",
    "restart",
    "pause_friday",
    "resume_friday",
    "status_friday",
    "show_dashboard",
    "enable_startup",
    "disable_startup",
    "startup_status",
    "exit_friday",
    "capabilities",
    "cancel_action",
    "conversation",
    "clarification",
    "unknown",
)

APP_ALIASES = {
    "chrome": ["chrome", "google chrome", "browser", "google"],
    "vscode": ["vs code", "visual studio code", "code", "vscode"],
    "explorer": ["file explorer", "explorer", "files"],
    "notepad": ["notepad", "note pad"],
}

INTENT_REQUIRED_FIELDS = {
    "open_app": ("target",),
    "close_app": ("target",),
    "switch_app": ("target",),
    "search_google": ("query",),
    "play_youtube": ("query",),
    "youtube_control": ("target",),
    "send_whatsapp_message": ("target", "content"),
    "set_whatsapp_auto_reply": ("value",),
    "create_file": ("path",),
    "read_file": ("path",),
    "open_file": ("path",),
    "locate_file": ("path",),
    "delete_file": ("path",),
    "find_file": ("query",),
    "set_volume": ("value",),
    "change_brightness": ("value",),
    "add_reminder": ("value", "content"),
}

SAFE_FILE_ROOTS = (
    Path.home() / "Desktop",
    Path.home() / "Documents",
    Path.home() / "Downloads",
    PROJECT_ROOT,
)

ACTIONABLE_INTENTS = {
    "open_app",
    "open_youtube",
    "close_app",
    "switch_app",
    "list_running_apps",
    "search_google",
    "play_youtube",
    "youtube_control",
    "youtube_control_next",
    "youtube_play_another",
    "system_info",
    "top_ram_app",
    "create_file",
    "read_file",
    "open_file",
    "locate_file",
    "delete_file",
    "find_file",
    "open_last_downloaded_file",
    "set_volume",
    "change_brightness",
    "add_reminder",
    "list_reminders",
    "send_whatsapp_message",
    "reply_whatsapp_message",
    "set_whatsapp_auto_reply",
    "shutdown",
    "restart",
    "pause_friday",
    "resume_friday",
    "status_friday",
    "show_dashboard",
    "enable_startup",
    "disable_startup",
    "startup_status",
    "exit_friday",
}

DANGEROUS_INTENTS = {"shutdown", "restart", "delete_file", "close_app"}
