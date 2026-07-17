from __future__ import annotations

from dataclasses import dataclass
from typing import Any


EXECUTE = "execute"
CLARIFY = "clarify"
REJECT = "reject"


@dataclass(frozen=True)
class ExecutionDecision:
    action: str
    reason: str
    message: str | None = None


class ExecutionManager:
    def decide(self, intent_data: dict[str, Any]) -> ExecutionDecision:
        if intent_data.get("requires_clarification"):
            return ExecutionDecision(
                CLARIFY,
                "intent_requires_clarification",
                intent_data.get("clarification_question"),
            )

        intent = str(intent_data.get("intent", "unknown"))
        if intent in {"conversation", "clarification", "unknown", "cancel_action", "exit_friday"}:
            return ExecutionDecision(EXECUTE, "non_action_or_safe_control")

        confidence = float(intent_data.get("confidence", 0.0))
        if confidence >= 0.85:
            return ExecutionDecision(EXECUTE, "high_confidence")
        if 0.70 <= confidence < 0.85:
            return ExecutionDecision(
                CLARIFY,
                "medium_confidence",
                "Say that one more time, a little more clearly.",
            )
        return ExecutionDecision(
            REJECT,
            "low_confidence",
            "I could not confirm that command safely.",
        )
