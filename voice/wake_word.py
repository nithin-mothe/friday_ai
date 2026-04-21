from __future__ import annotations

from config.constants import WAKE_WORDS


class WakeWordDetector:
    def __init__(self, wake_words: tuple[str, ...] = WAKE_WORDS) -> None:
        self.wake_words = tuple(word.lower() for word in wake_words)

    def is_wake_word_present(self, text: str) -> bool:
        lowered = text.lower().strip()
        return any(phrase in lowered for phrase in self.wake_words)

    def strip_wake_word(self, text: str) -> str:
        cleaned = text.strip()
        lowered = cleaned.lower()
        for phrase in sorted(self.wake_words, key=len, reverse=True):
            if lowered.startswith(phrase):
                return cleaned[len(phrase):].strip(" ,.!?")
        return cleaned
