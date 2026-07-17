from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from core.entity_resolver import EntityResolver
from utils.helpers import normalize_whitespace


_NUMBER_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
}


@dataclass(frozen=True)
class ContextBindResult:
    handled: bool
    intent_data: dict[str, Any] | None = None
    parsed_fields: tuple[str, ...] = ()


class ContextBinder:
    def __init__(self) -> None:
        self.entity_resolver = EntityResolver()

    def bind(self, pending_action: dict[str, Any] | None, user_text: str) -> ContextBindResult:
        if not pending_action or pending_action.get("awaiting_confirmation"):
            return ContextBindResult(False)

        missing_fields = list(pending_action.get("missing_fields") or [])
        if not missing_fields:
            return ContextBindResult(False)

        parameters = dict(pending_action.get("parameters") or {})
        parsed_fields: list[str] = []

        for field_name in list(missing_fields):
            parsed = self._parse_field(
                field_name=field_name,
                user_text=user_text,
                intent=str(pending_action.get("intent", "unknown")),
            )
            if parsed is None:
                continue
            parameters[field_name] = parsed
            parsed_fields.append(field_name)
            missing_fields.remove(field_name)

        if not parsed_fields:
            return ContextBindResult(False)

        bound = {
            **pending_action,
            "parameters": parameters,
            "requires_clarification": bool(missing_fields),
            "missing_fields": missing_fields,
            "clarification_question": None if not missing_fields else pending_action.get("clarification_question"),
            "confidence": max(float(pending_action.get("confidence", 0.0)), 0.97),
            "source": "context_binder",
            "target": parameters.get("target"),
            "query": parameters.get("query"),
            "path": parameters.get("path"),
            "content": parameters.get("content"),
            "value": parameters.get("value"),
        }
        return ContextBindResult(True, bound, tuple(parsed_fields))

    def _parse_field(self, *, field_name: str, user_text: str, intent: str) -> Any:
        cleaned = normalize_whitespace(user_text).strip(" .,!?")
        if not cleaned:
            return None

        if field_name == "value":
            return self._parse_time_or_number(cleaned, intent=intent)
        if field_name == "target":
            if intent in {"open_app", "close_app", "switch_app"}:
                return self.entity_resolver.normalize_app(cleaned)
            if intent == "send_whatsapp_message":
                return self.entity_resolver.normalize_contact(cleaned)
        if field_name in {"query", "content", "path"}:
            return cleaned
        return None

    def _parse_time_or_number(self, text: str, *, intent: str) -> int | None:
        if intent == "add_reminder":
            return self._parse_minutes(text)

        digits = re.search(r"\b(\d{1,3})\b", text)
        if digits:
            return max(0, min(100, int(digits.group(1))))

        lowered = text.lower()
        for word, value in _NUMBER_WORDS.items():
            if re.search(rf"\b{re.escape(word)}\b", lowered):
                return value
        return None

    def _parse_minutes(self, text: str) -> int | None:
        lowered = text.lower()
        numeric_match = re.search(r"\b(\d{1,4})\b", lowered)
        number = int(numeric_match.group(1)) if numeric_match else self._word_number(lowered)
        if number is None:
            return None

        if re.search(r"\b(hour|hours|hr|hrs)\b", lowered):
            return max(1, number * 60)
        if re.search(r"\b(second|seconds|sec|secs)\b", lowered):
            return max(1, round(number / 60))
        if re.search(r"\b(minute|minutes|min|mins)\b", lowered) or lowered.startswith("after ") or lowered.startswith("in "):
            return max(1, number)
        return max(1, number)

    def _word_number(self, text: str) -> int | None:
        tokens = [token for token in re.findall(r"[a-z]+", text.lower()) if token]
        total = 0
        matched = False
        for token in tokens:
            if token in {"and", "minute", "minutes", "min", "mins", "after", "in", "hour", "hours", "hr", "hrs"}:
                continue
            value = _NUMBER_WORDS.get(token)
            if value is None:
                continue
            matched = True
            total += value
        return total if matched else None
