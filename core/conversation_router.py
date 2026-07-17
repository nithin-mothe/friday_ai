from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from core.mode_manager import TEACHING_MODE
from utils.helpers import normalize_whitespace


_COMMAND_PREFIXES = (
    "open",
    "launch",
    "start",
    "close",
    "quit",
    "switch",
    "focus",
    "search",
    "google",
    "look up",
    "play",
    "pause",
    "resume",
    "next",
    "previous",
    "forward",
    "backward",
    "set",
    "change",
    "find",
    "read",
    "create",
    "delete",
    "send",
    "reply",
    "remind",
    "shutdown",
    "restart",
    "locate",
)

_POLITE_ACTION_PREFIXES = (
    r"^(?:please\s+)?(?:can|could|would)\s+you\s+(?:please\s+)?",
    r"^(?:please\s+)?(?:i\s+want\s+you\s+to|i\s+need\s+you\s+to|i\s+would\s+like\s+you\s+to)\s+",
    r"^(?:please\s+)?(?:would\s+you\s+mind|can\s+you\s+help\s+me)\s+",
)

_COMMAND_QUESTION_EXCEPTIONS = (
    "what apps are running",
    "what is running",
    "what is open",
    "what's open",
    "what are my reminders",
    "what can you do",
    "your capabilities",
    "battery percentage",
    "system status",
    "ram usage",
    "disk usage",
)

_QUESTION_CONVERSATION_PREFIXES = (
    "who is",
    "who was",
    "what is",
    "what are",
    "what was",
    "why is",
    "why are",
    "how is",
    "how are",
    "how does",
    "how do",
    "can you tell me",
    "could you tell me",
    "i want you to tell",
    "i want to know",
    "i want to learn",
    "i need to know",
    "know about",
)

_EXPLICIT_CONVERSATION_PREFIXES = (
    "hi",
    "hey",
    "hello",
    "good morning",
    "good afternoon",
    "good evening",
    "thanks",
    "thank you",
    "explain",
    "teach",
    "tell me",
    "talk to me",
    "chat with me",
    "let's talk",
    "lets talk",
    "can we talk",
    "could we talk",
    "how do you",
    "what do you",
    "what do you think",
    "why do you",
    "who are you",
    "do you know",
    "do you want",
    "are you",
    "how are you",
    "should i",
    "would you",
    "give me advice",
    "help me decide",
    "help me understand",
    "want to create",
    "want to build",
    "i'm wondering",
    "i wonder",
    "i feel",
    "i'm feeling",
    "i am feeling",
    "i think",
    "i need advice",
    "my name is",
    "call me",
)

_CONVERSATION_CONTAINS = (
    "explain me",
    "teach me",
    "help me understand",
    "rate yourself",
    "anything else",
    "do that for me",
    "turn this teaching",
    "what should i do",
    "what would you do",
    "can we just talk",
    "i want to talk",
    "i need to talk",
    "i feel like",
    "i am stuck",
    "i'm stuck",
    "that makes sense",
    "tell me more",
    "go on",
    "want you to tell",
    "want to know",
    "want to learn",
    "key difference",
)

_TEACHING_FOLLOWUPS = (
    "deeper",
    "more about",
    "continue",
    "continue that",
    "go deeper",
    "tell me more",
    "go on",
    "gamification",
    "syntax",
    "applications",
    "use cases",
    "about ",
)


@dataclass(frozen=True)
class ConversationRoute:
    handled: bool
    intent_data: dict[str, Any] | None = None
    reason: str | None = None


class ConversationRouter:
    def route(
        self,
        user_text: str,
        *,
        has_pending_action: bool,
        current_mode: str,
        extracted_entity: Any | None = None,
    ) -> ConversationRoute:
        cleaned = normalize_whitespace(user_text).lower()
        if not cleaned or has_pending_action:
            return ConversationRoute(False)

        if self._looks_like_action_request(cleaned):
            return ConversationRoute(False)

        if getattr(extracted_entity, "kind", None) == "app":
            return ConversationRoute(False)

        if any(exception in cleaned for exception in _COMMAND_QUESTION_EXCEPTIONS):
            return ConversationRoute(False)

        if any(cleaned.startswith(prefix) for prefix in _QUESTION_CONVERSATION_PREFIXES):
            return ConversationRoute(True, self._conversation_intent(user_text, "question_prefix"), "question_prefix")

        if any(cleaned.startswith(prefix) for prefix in _EXPLICIT_CONVERSATION_PREFIXES):
            return ConversationRoute(True, self._conversation_intent(user_text, "explicit_prefix"), "explicit_prefix")

        if any(marker in cleaned for marker in _CONVERSATION_CONTAINS):
            return ConversationRoute(True, self._conversation_intent(user_text, "contains_marker"), "contains_marker")

        if current_mode == TEACHING_MODE and (
            any(marker in cleaned for marker in _TEACHING_FOLLOWUPS)
            or cleaned.startswith("about ")
        ):
            return ConversationRoute(True, self._conversation_intent(user_text, "teaching_followup"), "teaching_followup")

        return ConversationRoute(False)

    def _looks_like_action_request(self, cleaned: str) -> bool:
        if any(cleaned.startswith(prefix) for prefix in _COMMAND_PREFIXES):
            return True

        for pattern in _POLITE_ACTION_PREFIXES:
            candidate = re.sub(pattern, "", cleaned).strip()
            if candidate != cleaned and any(candidate.startswith(prefix) for prefix in _COMMAND_PREFIXES):
                return True
        return False

    def _conversation_intent(self, user_text: str, source: str) -> dict[str, Any]:
        return {
            "intent": "conversation",
            "confidence": 0.97,
            "source": f"conversation_router:{source}",
            "parameters": {
                "target": None,
                "query": None,
                "path": None,
                "content": user_text,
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
            "content": user_text,
            "value": None,
        }
