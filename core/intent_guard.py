from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from config.constants import ACTIONABLE_INTENTS
from utils.helpers import normalize_whitespace


AMBIGUOUS_EXECUTION_MARKERS = (
    "sounds great",
    "go ahead",
    "that works",
    "fine",
    "okay",
    "ok",
    "sure",
    "nice",
)


@dataclass(frozen=True)
class GuardDecision:
    allowed: bool
    reason: str | None = None
    clarification: str | None = None


class IntentGuard:
    def should_execute(
        self,
        *,
        user_text: str,
        intent_data: dict[str, Any],
        current_mode: str,
        has_pending_action: bool,
    ) -> GuardDecision:
        intent = str(intent_data.get("intent", "unknown"))
        confidence = float(intent_data.get("confidence", 0.0))
        cleaned = normalize_whitespace(user_text).lower()

        if intent in {"conversation", "clarification", "unknown", "cancel_action", "exit_friday"}:
            return GuardDecision(True)

        if intent_data.get("requires_clarification"):
            return GuardDecision(True)

        if has_pending_action:
            return GuardDecision(True)

        if confidence >= 0.85:
            return GuardDecision(True)

        if self._is_ambiguous(cleaned) and intent in ACTIONABLE_INTENTS:
            return GuardDecision(
                False,
                "ambiguous_input_blocks_action",
                "Give me one clear command.",
            )

        if confidence < 0.70:
            return GuardDecision(
                False,
                "low_confidence_blocks_action",
                "I could not confirm that command safely.",
            )

        return GuardDecision(True)

    def _is_ambiguous(self, text: str) -> bool:
        if not text:
            return True
        words = text.split()
        if len(words) <= 3 and any(marker == text for marker in AMBIGUOUS_EXECUTION_MARKERS):
            return True
        return any(marker in text for marker in AMBIGUOUS_EXECUTION_MARKERS) and len(words) <= 5
