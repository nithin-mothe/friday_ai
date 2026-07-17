from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from utils.helpers import normalize_whitespace


@dataclass(frozen=True)
class IntentCorrection:
    intent_data: dict[str, Any]
    changes: dict[str, Any] = field(default_factory=dict)


class IntentCorrector:
    def correct(
        self,
        *,
        user_text: str,
        intent_data: dict[str, Any],
        extracted_entity: Any | None = None,
    ) -> IntentCorrection:
        corrected = dict(intent_data)
        parameters = dict(corrected.get("parameters") or {})
        changes: dict[str, Any] = {}
        cleaned_text = normalize_whitespace(user_text).lower()
        entity_kind = getattr(extracted_entity, "kind", None)
        entity_value = getattr(extracted_entity, "value", None)

        path_value = str(parameters.get("path") or "")
        if corrected.get("intent") == "read_file" and "explorer" in path_value.lower():
            corrected = self._swap_to_open_app(corrected, "explorer")
            changes["intent"] = "open_app"
            changes["target"] = "explorer"
            return IntentCorrection(corrected, changes)

        if corrected.get("intent") in {"open_app", "close_app", "switch_app"} and not parameters.get("target"):
            if entity_kind == "app" and entity_value:
                parameters["target"] = entity_value
                corrected["parameters"] = parameters
                corrected["target"] = entity_value
                corrected["requires_clarification"] = False
                corrected["missing_fields"] = []
                corrected["clarification_question"] = None
                corrected["confidence"] = max(float(corrected.get("confidence", 0.0)), 0.96)
                changes["target"] = entity_value

        if entity_kind == "app" and entity_value and corrected.get("intent") in {
            "clarification",
            "unknown",
            "conversation",
            "read_file",
        }:
            if cleaned_text.startswith(("open ", "launch ", "start ")):
                corrected = self._swap_to_open_app(corrected, entity_value)
                changes["intent"] = "open_app"
                changes["target"] = entity_value
            elif cleaned_text.startswith(("close ", "quit ", "kill ")):
                corrected = self._swap_to_open_app(corrected, entity_value, intent="close_app")
                changes["intent"] = "close_app"
                changes["target"] = entity_value
            elif cleaned_text.startswith(("switch to ", "bring up ", "focus ")):
                corrected = self._swap_to_open_app(corrected, entity_value, intent="switch_app")
                changes["intent"] = "switch_app"
                changes["target"] = entity_value

        return IntentCorrection(corrected, changes)

    def _swap_to_open_app(
        self,
        intent_data: dict[str, Any],
        target: str,
        *,
        intent: str = "open_app",
    ) -> dict[str, Any]:
        parameters = {
            "target": target,
            "query": None,
            "path": None,
            "content": None,
            "value": None,
        }
        corrected = {
            **intent_data,
            "intent": intent,
            "parameters": parameters,
            "target": target,
            "query": None,
            "path": None,
            "content": None,
            "value": None,
            "requires_clarification": False,
            "missing_fields": [],
            "clarification_question": None,
            "confidence": max(float(intent_data.get("confidence", 0.0)), 0.96),
        }
        return corrected
