from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from config.constants import INTENT_REQUIRED_FIELDS, SUPPORTED_APPS, SUPPORTED_YOUTUBE_CONTROLS


@dataclass(frozen=True)
class ActionValidationResult:
    intent_data: dict[str, Any]
    valid: bool
    message: str | None = None


class ActionValidator:
    def validate(self, intent_data: dict[str, Any]) -> ActionValidationResult:
        validated = dict(intent_data)
        parameters = dict(validated.get("parameters") or {})
        intent = str(validated.get("intent", "unknown"))

        missing_fields = list(validated.get("missing_fields") or [])
        if not missing_fields:
            for field_name in INTENT_REQUIRED_FIELDS.get(intent, ()):
                if parameters.get(field_name) in (None, ""):
                    missing_fields.append(field_name)

        if intent in {"open_app", "close_app", "switch_app"}:
            target = parameters.get("target")
            if target not in SUPPORTED_APPS:
                parameters["target"] = None
                missing_fields = ["target"]

        if intent == "youtube_control":
            target = parameters.get("target")
            if target not in SUPPORTED_YOUTUBE_CONTROLS:
                parameters["target"] = None
                missing_fields = ["target"]

        validated["parameters"] = parameters
        validated["target"] = parameters.get("target")
        validated["query"] = parameters.get("query")
        validated["path"] = parameters.get("path")
        validated["content"] = parameters.get("content")
        validated["value"] = parameters.get("value")

        if missing_fields:
            validated["requires_clarification"] = True
            validated["missing_fields"] = missing_fields
            validated["clarification_question"] = validated.get("clarification_question") or self._question(
                intent=intent,
                field_name=missing_fields[0],
            )
            return ActionValidationResult(validated, False, validated["clarification_question"])

        validated["requires_clarification"] = False
        validated["missing_fields"] = []
        return ActionValidationResult(validated, True)

    def _question(self, *, intent: str, field_name: str) -> str:
        question_map = {
            ("open_app", "target"): "Which app should I open?",
            ("close_app", "target"): "Which app should I close?",
            ("switch_app", "target"): "Which app should I switch to?",
            ("read_file", "path"): "Which file should I read?",
            ("open_file", "path"): "Which file should I open?",
            ("locate_file", "path"): "Which file should I locate?",
            ("delete_file", "path"): "Which file should I delete?",
            ("create_file", "path"): "What file path should I create?",
            ("search_google", "query"): "What should I search for?",
            ("play_youtube", "query"): "What should I play?",
            ("send_whatsapp_message", "content"): "What should the message say?",
            ("add_reminder", "value"): "After how many minutes?",
        }
        return question_map.get((intent, field_name), "I need one more detail.")
