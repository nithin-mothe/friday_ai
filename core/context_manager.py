from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from config.settings import settings
from utils.logger import get_logger


logger = get_logger()


YES_WORDS = {"yes", "yeah", "yep", "confirm", "go ahead", "do it", "sure", "okay"}
NO_WORDS = {"no", "nope", "cancel", "stop", "do not", "don't", "never mind"}


@dataclass
class ConversationState:
    pending_action: dict[str, Any] | None = None
    last_intent: dict[str, Any] | None = None
    follow_up_expires_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class ContextManager:
    def __init__(self) -> None:
        self.state = ConversationState()

    def get_pending_action(self) -> dict[str, Any] | None:
        return self.state.pending_action

    def get_last_intent(self) -> dict[str, Any] | None:
        return self.state.last_intent

    def has_pending_action(self) -> bool:
        return self.state.pending_action is not None

    def set_pending_action(self, intent_data: dict[str, Any]) -> None:
        self.state.pending_action = dict(intent_data)
        self.activate_follow_up_window()

    def clear_pending_action(self) -> None:
        self.state.pending_action = None
        self.state.follow_up_expires_at = None

    def remember_intent(self, intent_data: dict[str, Any]) -> None:
        self.state.last_intent = dict(intent_data)

    def activate_follow_up_window(self) -> None:
        self.state.follow_up_expires_at = datetime.now(timezone.utc) + timedelta(
            seconds=settings.wake_follow_up_seconds
        )

    def update_after_turn(self, intent_data: dict[str, Any]) -> None:
        self.remember_intent(intent_data)
        if intent_data.get("requires_clarification") or intent_data.get("awaiting_confirmation"):
            self.set_pending_action(intent_data)
        else:
            self.clear_pending_action()

    def can_accept_without_wake_word(self) -> bool:
        expires_at = self.state.follow_up_expires_at
        if expires_at is None:
            return False
        if datetime.now(timezone.utc) <= expires_at:
            return True
        self.state.follow_up_expires_at = None
        return False

    def try_resolve_with_pending(self, user_text: str) -> dict[str, Any] | None:
        pending = self.state.pending_action
        if not pending:
            return None

        normalized_text = user_text.strip()
        lowered = normalized_text.lower()
        parameters = dict(pending.get("parameters") or {})
        missing_fields = list(pending.get("missing_fields") or [])

        if pending.get("awaiting_confirmation"):
            if lowered in YES_WORDS:
                resolved = dict(pending)
                resolved["awaiting_confirmation"] = False
                resolved["requires_clarification"] = False
                resolved["clarification_question"] = None
                resolved["confidence"] = 1.0
                resolved["parameters"] = parameters
                logger.info("Pending dangerous action confirmed by user.")
                return resolved
            if lowered in NO_WORDS:
                logger.info("Pending dangerous action canceled by user.")
                return self._cancel_intent()
            return {
                **pending,
                "parameters": parameters,
                "requires_clarification": True,
                "clarification_question": "Please say yes to confirm or no to cancel.",
            }

        if not missing_fields:
            return None

        field_name = missing_fields[0]
        parameters[field_name] = self._parse_follow_up_value(field_name, normalized_text)
        remaining = missing_fields[1:] if parameters[field_name] is not None else missing_fields
        clarification_question = None
        if remaining:
            clarification_question = pending.get("clarification_question")

        resolved = {
            **pending,
            "parameters": parameters,
            "requires_clarification": bool(remaining),
            "missing_fields": remaining,
            "clarification_question": clarification_question,
            "awaiting_confirmation": bool(pending.get("awaiting_confirmation", False)),
            "confidence": max(float(pending.get("confidence", 0.0)), 0.95),
            "target": parameters.get("target"),
            "query": parameters.get("query"),
            "path": parameters.get("path"),
            "content": parameters.get("content"),
            "value": parameters.get("value"),
        }

        if parameters[field_name] is None:
            resolved["requires_clarification"] = True
            resolved["clarification_question"] = self._reprompt_for_field(field_name)
            logger.info("Pending follow-up could not be resolved for field=%s", field_name)
            return resolved

        logger.info("Pending follow-up resolved for intent=%s field=%s", resolved["intent"], field_name)
        return resolved

    def _parse_follow_up_value(self, field_name: str, user_text: str) -> Any:
        if field_name == "value":
            digits = "".join(character for character in user_text if character.isdigit())
            if not digits:
                return None
            try:
                number = int(digits)
            except ValueError:
                return None
            return max(0, min(number, 100))
        return user_text.strip() or None

    def _reprompt_for_field(self, field_name: str) -> str:
        prompts = {
            "query": "I still need the search or playback topic.",
            "target": "I still need the application name.",
            "path": "I still need the file path.",
            "value": "I still need a number from 0 to 100.",
        }
        return prompts.get(field_name, "I still need a bit more detail.")

    def _cancel_intent(self) -> dict[str, Any]:
        return {
            "intent": "cancel_action",
            "confidence": 1.0,
            "parameters": {
                "target": None,
                "query": None,
                "path": None,
                "content": None,
                "value": None,
            },
            "requires_clarification": False,
            "missing_fields": [],
            "clarification_question": None,
            "awaiting_confirmation": False,
            "target": None,
            "query": None,
            "path": None,
            "content": None,
            "value": None,
        }
