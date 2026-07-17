from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from utils.helpers import normalize_whitespace


@dataclass(frozen=True)
class ResultValidation:
    result: dict[str, Any]
    valid: bool


class ResultValidator:
    def validate(self, intent_data: dict[str, Any], action_result: dict[str, Any] | None) -> ResultValidation:
        if not isinstance(action_result, dict):
            return ResultValidation({"error": "The action did not return a valid result."}, False)

        normalized = dict(action_result)
        if normalized.get("error"):
            normalized["error"] = normalize_whitespace(str(normalized["error"]))
            return ResultValidation(normalized, False)

        for key in ("message", "follow_up"):
            if key in normalized and normalized[key] is not None:
                normalized[key] = normalize_whitespace(str(normalized[key]))

        if normalized.get("message") or normalized.get("follow_up") or normalized.get("conversation_mode"):
            return ResultValidation(normalized, True)

        intent = str(intent_data.get("intent", "unknown")).replace("_", " ")
        return ResultValidation({"error": f"The {intent} action returned no usable result."}, False)
