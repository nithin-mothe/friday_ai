from __future__ import annotations

from dataclasses import dataclass

from utils.helpers import normalize_whitespace


@dataclass(frozen=True)
class StateDecision:
    cancel: bool
    message: str | None = None


@dataclass
class IntentRuntimeState:
    active_intent: str | None = None
    last_question: str | None = None
    question_repeats: int = 0
    failure_count: int = 0


class IntentStateManager:
    def __init__(self) -> None:
        self.state = IntentRuntimeState()

    def activate(self, intent_data: dict[str, object]) -> None:
        intent = str(intent_data.get("intent", "unknown"))
        if intent != self.state.active_intent:
            self.state.failure_count = 0
            self.state.question_repeats = 0
            self.state.last_question = None
        self.state.active_intent = intent

    def note_question(self, intent_data: dict[str, object]) -> StateDecision:
        question = normalize_whitespace(str(intent_data.get("clarification_question") or "")).lower()
        intent = str(intent_data.get("intent", "unknown"))
        if not question:
            return StateDecision(False)

        if question == self.state.last_question and intent == self.state.active_intent:
            self.state.question_repeats += 1
        else:
            self.state.question_repeats = 0
            self.state.last_question = question
            self.state.active_intent = intent

        if self.state.question_repeats >= 1:
            self.clear()
            return StateDecision(True, "Canceled that request. Give me a fresh command.")
        return StateDecision(False)

    def note_failure(self) -> StateDecision:
        self.state.failure_count += 1
        if self.state.failure_count >= 1:
            self.clear()
            return StateDecision(True, "Canceled that request. Give me a fresh command.")
        return StateDecision(False)

    def clear(self) -> None:
        self.state = IntentRuntimeState()
