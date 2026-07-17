from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.entity_resolver import EntityResolver
from utils.helpers import normalize_whitespace


@dataclass(frozen=True)
class FollowUpResult:
    handled: bool
    intent_data: dict[str, Any] | None = None


class FollowUpManager:
    def __init__(self) -> None:
        self.entity_resolver = EntityResolver()

    def resolve(self, pending_action: dict[str, Any] | None, user_text: str) -> FollowUpResult:
        if not pending_action or pending_action.get("awaiting_confirmation"):
            return FollowUpResult(False)

        missing_fields = list(pending_action.get("missing_fields") or [])
        if not missing_fields:
            return FollowUpResult(False)

        parameters = dict(pending_action.get("parameters") or {})
        field_name = missing_fields[0]
        value = self._parse_value(
            field_name,
            user_text,
            intent=str(pending_action.get("intent", "unknown")),
        )
        if value is None:
            resolved = dict(pending_action)
            resolved["requires_clarification"] = True
            resolved["clarification_question"] = self._reprompt(field_name)
            return FollowUpResult(True, resolved)

        parameters[field_name] = value
        remaining = missing_fields[1:]
        resolved = {
            **pending_action,
            "parameters": parameters,
            "requires_clarification": bool(remaining),
            "missing_fields": remaining,
            "clarification_question": None if not remaining else self._reprompt(remaining[0]),
            "confidence": max(float(pending_action.get("confidence", 0.0)), 0.95),
            "source": "followup_manager",
            "target": parameters.get("target"),
            "query": parameters.get("query"),
            "path": parameters.get("path"),
            "content": parameters.get("content"),
            "value": parameters.get("value"),
        }
        return FollowUpResult(True, resolved)

    def _parse_value(self, field_name: str, user_text: str, *, intent: str) -> Any:
        cleaned = normalize_whitespace(user_text).strip(" .,!?")
        if not cleaned:
            return None
        if field_name == "value":
            digits = "".join(character for character in cleaned if character.isdigit())
            if digits:
                return max(0, min(int(digits), 100))
            word_map = {
                "zero": 0,
                "ten": 10,
                "twenty": 20,
                "thirty": 30,
                "forty": 40,
                "fifty": 50,
                "sixty": 60,
                "seventy": 70,
                "eighty": 80,
                "ninety": 90,
                "hundred": 100,
            }
            for word, value in word_map.items():
                if word in cleaned.lower().split():
                    return value
            return None
        if field_name == "target":
            if intent in {"open_app", "close_app", "switch_app"}:
                return self.entity_resolver.normalize_app(cleaned)
            if intent == "send_whatsapp_message":
                return self.entity_resolver.normalize_contact(cleaned)
        return cleaned

    def _reprompt(self, field_name: str) -> str:
        prompts = {
            "value": "What number should I use?",
            "query": "What should I search or play?",
            "target": "Which app or contact should I use?",
            "content": "What should the message or reminder say?",
            "path": "Which file path should I use?",
        }
        return prompts.get(field_name, "I need one more detail.")
