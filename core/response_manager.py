from __future__ import annotations

from typing import Any

from utils.helpers import normalize_whitespace


class ResponseManager:
    def action_started(self, message: str | None = None) -> str:
        return self._finalize(message or "Working on it.")

    def success(self, intent_data: dict[str, Any], action_result: dict[str, Any]) -> str:
        message = str(action_result.get("message") or "").strip()
        if message:
            return self._finalize(message)
        intent = str(intent_data.get("intent", "unknown"))
        fallbacks = {
            "list_running_apps": "Here are your running apps.",
            "system_info": "Here is your system status.",
            "top_ram_app": "Here is the top RAM app.",
            "search_google": "Searching Google now.",
            "play_youtube": "Playing that on YouTube.",
            "open_app": "Opening it now.",
            "close_app": "Closed it.",
            "switch_app": "Switching now.",
        }
        return self._finalize(fallbacks.get(intent, "Done."))

    def clarification(self, message: str | None = None) -> str:
        return self._finalize(message or "Say that one more time.")

    def rejection(self, message: str | None = None) -> str:
        return self._finalize(message or "I could not confirm that command safely.")

    def confirmation_request(self, action_name: str) -> str:
        return self._finalize(f"Confirm {action_name}. Say yes or cancel.")

    def error(self, message: str | None = None) -> str:
        return self._finalize(message or "I hit a problem.")

    def _finalize(self, text: str) -> str:
        cleaned = normalize_whitespace(text).replace("..", ".")
        if not cleaned:
            return "Done."
        return cleaned
