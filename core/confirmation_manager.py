from __future__ import annotations

from dataclasses import dataclass
from typing import Any


YES_WORDS = {"yes", "yeah", "yep", "confirm", "do it", "go ahead", "sure", "okay", "ok"}
NO_WORDS = {"no", "nope", "cancel", "stop", "never mind", "abort"}


@dataclass(frozen=True)
class ConfirmationResult:
    handled: bool
    intent_data: dict[str, Any] | None = None
    canceled: bool = False
    message: str | None = None


class ConfirmationManager:
    def resolve(self, pending_action: dict[str, Any] | None, user_text: str) -> ConfirmationResult:
        if not pending_action or not pending_action.get("awaiting_confirmation"):
            return ConfirmationResult(False)

        lowered = user_text.strip().lower().strip(" .,!?")
        if self._matches(lowered, YES_WORDS):
            resolved = dict(pending_action)
            resolved["awaiting_confirmation"] = False
            resolved["requires_clarification"] = False
            resolved["clarification_question"] = None
            resolved["confidence"] = 1.0
            resolved["source"] = "confirmation_manager"
            return ConfirmationResult(True, resolved)

        if self._matches(lowered, NO_WORDS):
            return ConfirmationResult(
                True,
                {
                    "intent": "cancel_action",
                    "confidence": 1.0,
                    "source": "confirmation_manager",
                    "parameters": {"target": None, "query": None, "path": None, "content": None, "value": None},
                    "requires_clarification": False,
                    "missing_fields": [],
                    "clarification_question": None,
                    "awaiting_confirmation": False,
                },
                canceled=True,
                message="Canceled.",
            )

        return ConfirmationResult(True, pending_action, message="Please say yes to confirm or cancel.")

    def _matches(self, text: str, options: set[str]) -> bool:
        if text in options:
            return True
        words = {word.strip(" .,!?") for word in text.split()}
        return any(option in words for option in options if " " not in option)
