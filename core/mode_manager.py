from __future__ import annotations

from dataclasses import dataclass

from utils.helpers import normalize_whitespace


COMMAND_MODE = "COMMAND_MODE"
CONVERSATION_MODE = "CONVERSATION_MODE"
TEACHING_MODE = "TEACHING_MODE"


COMMAND_MARKERS = (
    "open",
    "close",
    "switch",
    "search",
    "find",
    "play",
    "set",
    "change",
    "shutdown",
    "restart",
    "remind",
)

TEACHING_MARKERS = (
    "explain",
    "teach",
    "learn",
    "step by step",
    "explain fully",
    "don't stop",
    "dont stop",
)


@dataclass(frozen=True)
class ModeDecision:
    mode: str
    continuous_mode: bool
    reason: str


class ModeManager:
    def detect_mode(self, user_text: str) -> ModeDecision:
        text = normalize_whitespace(user_text).lower()
        continuous_mode = self.detect_continuous_mode(text)

        if continuous_mode or any(marker in text for marker in TEACHING_MARKERS):
            return ModeDecision(TEACHING_MODE, continuous_mode, "teaching_marker")

        if any(self._contains_command_marker(text, marker) for marker in COMMAND_MARKERS):
            return ModeDecision(COMMAND_MODE, continuous_mode, "command_marker")

        return ModeDecision(CONVERSATION_MODE, continuous_mode, "default_conversation")

    def should_switch_mode(self, current_mode: str | None, new_mode: str) -> bool:
        if current_mode is None:
            return True
        if current_mode == new_mode:
            return False
        return True

    def detect_continuous_mode(self, text: str) -> bool:
        markers = (
            "explain fully",
            "don't stop",
            "dont stop",
            "teach step by step",
            "step by step",
            "continue explaining",
            "keep going",
        )
        return any(marker in text for marker in markers)

    def _contains_command_marker(self, text: str, marker: str) -> bool:
        return text == marker or text.startswith(f"{marker} ") or f" {marker} " in f" {text} "
