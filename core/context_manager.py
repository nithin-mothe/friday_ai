from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from config.settings import settings
from core.mode_manager import CONVERSATION_MODE
from utils.logger import get_logger


logger = get_logger()


YES_WORDS = {"yes", "yeah", "yep", "confirm", "go ahead", "do it", "sure", "okay", "ok", "please do"}
NO_WORDS = {"no", "nope", "cancel", "stop", "do not", "don't", "never mind", "abort"}


@dataclass
class ConversationState:
    pending_action: dict[str, Any] | None = None
    last_intent: dict[str, Any] | None = None
    follow_up_expires_at: datetime | None = None
    current_mode: str = CONVERSATION_MODE
    current_topic: str | None = None
    current_goal: str | None = None
    conversation_depth: int = 0
    continuous_mode: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class ContextManager:
    def __init__(self) -> None:
        self.state = ConversationState()

    def get_pending_action(self) -> dict[str, Any] | None:
        return self.state.pending_action

    def get_last_intent(self) -> dict[str, Any] | None:
        return self.state.last_intent

    def get_current_mode(self) -> str:
        return self.state.current_mode

    def set_current_mode(self, mode: str) -> None:
        if mode != self.state.current_mode:
            logger.info("Mode changed: %s -> %s", self.state.current_mode, mode)
            self.state.current_mode = mode

    def set_continuous_mode(self, enabled: bool) -> None:
        self.state.continuous_mode = enabled

    def remember_metadata(self, **values: Any) -> None:
        for key, value in values.items():
            if value is None:
                continue
            self.state.metadata[key] = value

    def get_metadata(self, key: str, default: Any = None) -> Any:
        return self.state.metadata.get(key, default)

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
            if intent_data.get("intent") in {"conversation", "clarification", "unknown", "capabilities"}:
                self.activate_follow_up_window()

    def update_behavioral_state(
        self,
        *,
        user_text: str,
        mode: str,
        continuous_mode: bool,
        intent_data: dict[str, Any],
    ) -> None:
        self.set_current_mode(mode)
        self.state.continuous_mode = bool(continuous_mode and mode == "TEACHING_MODE")
        intent = str(intent_data.get("intent", "unknown"))
        if intent in {"conversation", "clarification", "unknown"} or mode == "TEACHING_MODE":
            self.state.conversation_depth += 1
        else:
            self.state.conversation_depth = 0

        topic = self._extract_topic(user_text)
        if topic:
            if topic != self.state.current_topic:
                self.state.conversation_depth = 1
            self.state.current_topic = topic
        elif mode != "TEACHING_MODE" and self._is_topic_reset_turn(user_text, intent):
            self.state.current_topic = None
            self.state.current_goal = None
            self.state.continuous_mode = False

        if self.state.continuous_mode:
            self.state.current_goal = "continuous_explanation"
        elif mode != "TEACHING_MODE":
            self.state.current_goal = None

    def get_context_anchor(self) -> dict[str, Any]:
        return {
            "current_mode": self.state.current_mode,
            "current_topic": self.state.current_topic,
            "current_goal": self.state.current_goal,
            "conversation_depth": self.state.conversation_depth,
            "continuous_mode": self.state.continuous_mode,
            "metadata": dict(self.state.metadata),
        }

    def drift_prompt(self) -> str | None:
        if self.state.current_topic and self.state.current_goal == "continuous_explanation":
            return f"You wanted to learn {self.state.current_topic}. Shall we continue?"
        return None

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
            if self._contains_confirmation(lowered, YES_WORDS):
                resolved = dict(pending)
                resolved["awaiting_confirmation"] = False
                resolved["requires_clarification"] = False
                resolved["clarification_question"] = None
                resolved["confidence"] = 1.0
                resolved["parameters"] = parameters
                resolved["source"] = "context_confirmation"
                resolved["validation"] = {
                    "passed": True,
                    "reason": None,
                    "parameter_score": 1.0,
                    "original_confidence": pending.get("confidence", 1.0),
                }
                logger.info("Pending dangerous action confirmed by user.")
                return resolved
            if self._contains_confirmation(lowered, NO_WORDS):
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
            "source": "context_follow_up",
            "validation": {
                "passed": not bool(remaining),
                "reason": None if not remaining else "missing_required_parameters",
                "parameter_score": 1.0 if not remaining else 0.5,
                "original_confidence": pending.get("confidence", 0.0),
            },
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

    def _extract_topic(self, user_text: str) -> str | None:
        lowered = user_text.lower().strip(" .,!?")
        for marker in (
            "explain me about",
            "explain about",
            "explain",
            "teach me about",
            "teach me",
            "teach",
            "learn about",
            "learn",
            "talk about",
            "discuss",
            "help me understand",
            "what do you think about",
        ):
            if marker in lowered:
                topic = lowered.split(marker, 1)[1].strip(" :,.!?")
                if topic:
                    return topic[:80]
        return None

    def _is_topic_reset_turn(self, user_text: str, intent: str) -> bool:
        if intent != "conversation":
            return True
        lowered = user_text.lower().strip(" .,!?")
        generic_markers = (
            "anything else",
            "rate yourself",
            "who are you",
            "how are you",
            "do you know about friday",
            "do you want to say",
        )
        if any(marker in lowered for marker in generic_markers):
            return True
        if lowered in {"continue", "continue that", "go on", "tell me more", "more", "go deeper"}:
            return False
        return len(lowered.split()) <= 6 and not any(
            marker in lowered
            for marker in ("java", "python", "code", "project", "app", "teach", "explain", "continue", "more")
        )

    def _contains_confirmation(self, text: str, options: set[str]) -> bool:
        if text in options:
            return True
        words = {word.strip(".,!?") for word in text.split()}
        return any(option in words for option in options if " " not in option)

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
            "source": "context_cancel",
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
            "validation": {
                "passed": True,
                "reason": None,
                "parameter_score": 1.0,
            },
            "target": None,
            "query": None,
            "path": None,
            "content": None,
            "value": None,
        }
