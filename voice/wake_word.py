from __future__ import annotations

import re

from config.constants import WAKE_WORDS


class WakeWordDetector:
    def __init__(self, wake_words: tuple[str, ...] = WAKE_WORDS) -> None:
        self.wake_words = tuple(word.lower() for word in wake_words)

    def is_wake_word_present(self, text: str) -> bool:
        cleaned = text.strip()
        return self._leading_wake_word(cleaned) is not None or self._trailing_wake_word(cleaned) is not None

    def strip_wake_word(self, text: str) -> str:
        cleaned = text.strip()
        leading = self._leading_wake_word(cleaned)
        if leading is not None:
            cleaned = re.sub(
                rf"^\s*{re.escape(leading)}\b[\s,]*",
                "",
                cleaned,
                flags=re.IGNORECASE,
            )
        trailing = self._trailing_wake_word(cleaned)
        if trailing is not None:
            cleaned = re.sub(
                rf"[\s,]*\b{re.escape(trailing)}\b[\s,.!?]*$",
                "",
                cleaned,
                flags=re.IGNORECASE,
            )
        return re.sub(r"\s+", " ", cleaned).strip(" ,.!?")

    def _leading_wake_word(self, text: str) -> str | None:
        for phrase in sorted(self.wake_words, key=len, reverse=True):
            if re.search(rf"^\s*{re.escape(phrase)}\b", text, flags=re.IGNORECASE):
                return phrase
        return None

    def _trailing_wake_word(self, text: str) -> str | None:
        lowered = text.lower().strip()
        if lowered.endswith("?"):
            return None
        if re.search(r"\b(what|why|how|who|do you|are you|would you|should i)\b", lowered):
            return None
        for phrase in sorted(self.wake_words, key=len, reverse=True):
            if re.search(rf"\b{re.escape(phrase)}\b[\s,.!?]*$", text, flags=re.IGNORECASE):
                prefix = re.sub(rf"\b{re.escape(phrase)}\b[\s,.!?]*$", "", lowered, flags=re.IGNORECASE).strip()
                if not prefix:
                    continue
                if len(prefix.split()) <= 8:
                    return phrase
        return None
