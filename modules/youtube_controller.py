from __future__ import annotations

import time

from core.query_cleaner import QueryCleaner
from utils.logger import get_logger


logger = get_logger()


class YouTubeController:
    def __init__(self) -> None:
        self.current_song: str | None = None
        self.current_media_state = "IDLE"
        self.query_cleaner = QueryCleaner()

    def open_youtube(self) -> dict[str, str]:
        try:
            import webbrowser

            webbrowser.open_new_tab("https://www.youtube.com")
            return {"message": "Opening YouTube."}
        except Exception as exc:
            logger.exception("Failed to open YouTube.")
            return {"error": f"Failed to open YouTube: {exc}"}

    def play(self, query: str | None) -> dict[str, str]:
        song = self.query_cleaner.clean(query or self.current_song or "", intent="play_youtube") or ""
        if not song:
            return {"error": "No song was provided."}
        for attempt in range(1, 3):
            try:
                self._play_on_youtube(song)
                self.current_song = song
                self.current_media_state = "ACTIVE"
                return {"message": f"Playing {song} on YouTube."}
            except Exception as exc:
                logger.warning("YouTube play attempt %s failed for query=%s: %s", attempt, song, exc)
                time.sleep(0.5)
        return {"error": f"Failed to play {song} on YouTube."}

    def play_another(self, query: str | None) -> dict[str, str]:
        song = self.query_cleaner.clean(query or "", intent="youtube_play_another") or ""
        if song:
            return self.play(song)
        if self.current_media_state == "ACTIVE":
            return self.control("next")
        return {"error": "Tell me the song name first."}

    def control(self, command: str | None) -> dict[str, str]:
        action = self._normalize_control(command)
        if action == "next" and self.current_media_state == "ACTIVE":
            return self._trigger_next_video()

        key_map = {
            "pause": ("k", "Paused video."),
            "resume": ("k", "Resumed video."),
            "forward": ("l", "Forwarded video."),
            "backward": ("j", "Rewound video."),
            "previous": ("shift+p", "Previous video."),
        }
        for attempt in range(1, 3):
            try:
                import pyautogui  # type: ignore

                if action in key_map:
                    key, message = key_map[action]
                    if "+" in key:
                        first, second = key.split("+", 1)
                        pyautogui.hotkey(first, second)
                    else:
                        pyautogui.press(key)
                    self.current_media_state = "ACTIVE"
                    return {"message": message}
                return {"error": f"Unsupported YouTube control: {command}"}
            except Exception as exc:
                logger.warning("YouTube control attempt %s failed for command=%s: %s", attempt, action, exc)
                time.sleep(0.2)
        return {"error": f"Failed to control YouTube: {command}"}

    def is_media_active(self) -> bool:
        return self.current_media_state == "ACTIVE"

    def _play_on_youtube(self, song: str) -> None:
        import pywhatkit  # type: ignore

        pywhatkit.playonyt(song)

    def _trigger_next_video(self) -> dict[str, str]:
        for attempt in range(1, 3):
            try:
                import pyautogui  # type: ignore

                pyautogui.hotkey("shift", "n")
                self.current_media_state = "ACTIVE"
                return {"message": "Next video."}
            except Exception as exc:
                logger.warning("YouTube next attempt %s failed: %s", attempt, exc)
                time.sleep(0.2)
        return {"error": "Failed to move to the next YouTube video."}

    def _normalize_control(self, command: str | None) -> str:
        action = (command or "").strip().lower()
        synonyms = {
            "next one": "next",
            "move next": "next",
            "previous one": "previous",
            "move previous": "previous",
        }
        return synonyms.get(action, action)
