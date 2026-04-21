from __future__ import annotations

import time
from typing import Any

from actions.app_control import AppControl
from actions.file_actions import FileActions
from actions.system_control import SystemControl
from actions.system_monitor import SystemMonitor
from actions.web_actions import WebActions
from config.constants import DANGEROUS_INTENTS
from config.settings import settings
from core.context_manager import ContextManager
from core.intent_engine import IntentEngine
from core.memory_engine import MemoryEngine
from core.response_generator import ResponseGenerator
from integrations.groq_client import GroqClient
from utils.logger import get_logger
from voice.listener import VoiceListener
from voice.speaker import Speaker
from voice.wake_word import WakeWordDetector


logger = get_logger()


class FridayAssistant:
    def __init__(self) -> None:
        settings.ensure_directories()
        self.memory = MemoryEngine()
        self.context = ContextManager()
        self.groq = GroqClient()
        self.intent_engine = IntentEngine(self.groq)
        self.response_generator = ResponseGenerator(settings.personality_mode, self.groq)
        self.listener = VoiceListener(groq_client=self.groq)
        self.speaker = Speaker()
        self.wake_word = WakeWordDetector()
        self.app_control = AppControl()
        self.web_actions = WebActions()
        self.system_control = SystemControl()
        self.system_monitor = SystemMonitor()
        self.file_actions = FileActions()

    def run(self) -> None:
        self.speaker.speak("FRIDAY online.")
        time.sleep(0.3)
        while True:
            try:
                recent_context = self.memory.get_recent_interactions()
                spoken_text = self.listener.listen()
                if not spoken_text:
                    continue

                has_wake_word = self.wake_word.is_wake_word_present(spoken_text)
                if has_wake_word:
                    user_text = self.wake_word.strip_wake_word(spoken_text)
                    logger.info("Wake word detected in speech.")
                elif self.context.can_accept_without_wake_word():
                    user_text = spoken_text.strip()
                    logger.info("Accepting follow-up without wake word.")
                elif settings.allow_direct_commands:
                    user_text = spoken_text.strip()
                    logger.info("Accepting direct spoken command without wake word.")
                else:
                    logger.info("Wake word missing; ignoring utterance: %s", spoken_text)
                    continue

                if not user_text:
                    self.context.activate_follow_up_window()
                    self.speaker.speak("I'm listening.")
                    continue

                intent_data = self.context.try_resolve_with_pending(user_text)
                if intent_data is None:
                    intent_data = self.intent_engine.classify(
                        user_text=user_text,
                        recent_context=recent_context,
                        pending_action=self.context.get_pending_action(),
                    )

                if (
                    settings.allow_direct_commands
                    and self._should_ignore_as_background(
                        user_text=user_text,
                        intent_data=intent_data,
                        has_wake_word=has_wake_word,
                    )
                ):
                    logger.info(
                        "Ignoring probable background speech: text=%s intent=%s confidence=%.2f",
                        user_text,
                        intent_data.get("intent"),
                        float(intent_data.get("confidence", 0.0)),
                    )
                    continue

                if settings.strict_mode and not intent_data.get("requires_clarification"):
                    if float(intent_data.get("confidence", 0.0)) < settings.confidence_threshold:
                        logger.warning(
                            "Strict mode blocked low-confidence intent: intent=%s confidence=%.2f",
                            intent_data.get("intent"),
                            float(intent_data.get("confidence", 0.0)),
                        )
                        blocked_intent = {
                            **intent_data,
                            "requires_clarification": True,
                            "clarification_question": "Please repeat the request with a bit more detail.",
                        }
                        self.context.set_pending_action(blocked_intent)
                        response = self.response_generator.low_confidence()
                        self.speaker.speak(response)
                        self.memory.save_interaction(
                            user_text=user_text,
                            assistant_text=response,
                            intent_data=blocked_intent,
                        )
                        continue

                logger.info(
                    "Intent ready for execution: intent=%s confidence=%.2f parameters=%s",
                    intent_data.get("intent"),
                    float(intent_data.get("confidence", 0.0)),
                    intent_data.get("parameters"),
                )
                action_result = self._handle_intent(intent_data)
                logger.info("Action result: %s", action_result)
                response = self.response_generator.generate(
                    user_text=user_text,
                    intent_data=intent_data,
                    action_result=action_result,
                    recent_context=recent_context,
                )
                self.context.update_after_turn(intent_data)
                self.speaker.speak(response)
                time.sleep(0.3)
                self.memory.save_interaction(
                    user_text=user_text,
                    assistant_text=response,
                    intent_data=intent_data,
                )
            except KeyboardInterrupt:
                logger.info("FRIDAY stopped by user.")
                break
            except Exception as exc:
                logger.exception("Unhandled main loop failure.")
                self.speaker.speak(f"I hit a problem: {exc}")

    def _handle_intent(self, intent_data: dict[str, Any]) -> dict[str, Any]:
        intent = intent_data.get("intent")
        parameters = intent_data.get("parameters") or {}

        if intent_data.get("requires_clarification"):
            return {
                "follow_up": self.response_generator.clarification(
                    intent_data.get("clarification_question")
                )
            }

        if intent == "cancel_action":
            self.context.clear_pending_action()
            return {"message": "Canceled."}

        if intent in DANGEROUS_INTENTS and intent_data.get("awaiting_confirmation"):
            question = "Please confirm by saying yes or cancel."
            intent_data["requires_clarification"] = True
            intent_data["clarification_question"] = question
            self.context.set_pending_action(intent_data)
            return {"follow_up": question}

        if intent == "open_app":
            return self.app_control.open_app(self._parameter(parameters, "target"))

        if intent == "search_google":
            return self.web_actions.google_search(self._parameter(parameters, "query"))

        if intent == "play_youtube":
            return self.web_actions.play_youtube(self._parameter(parameters, "query"))

        if intent == "system_info":
            return self.system_monitor.get_system_info()

        if intent == "create_file":
            return self.file_actions.create_file(
                self._parameter(parameters, "path"),
                self._parameter(parameters, "content"),
            )

        if intent == "read_file":
            return self.file_actions.read_file(self._parameter(parameters, "path"))

        if intent == "delete_file":
            return self.file_actions.delete_file(self._parameter(parameters, "path"))

        if intent == "set_volume":
            return self.system_control.set_volume(self._parameter(parameters, "value"))

        if intent == "change_brightness":
            return self.system_control.change_brightness(self._parameter(parameters, "value"))

        if intent == "shutdown":
            return self.system_control.shutdown()

        if intent == "restart":
            return self.system_control.restart()

        if intent in {"conversation", "clarification", "unknown"}:
            return {"conversation_mode": True}

        return {"error": f"Unsupported intent: {intent}"}

    def _parameter(self, parameters: dict[str, Any], key: str) -> Any:
        return parameters.get(key)

    def _should_ignore_as_background(
        self,
        *,
        user_text: str,
        intent_data: dict[str, Any],
        has_wake_word: bool,
    ) -> bool:
        if has_wake_word or self.context.has_pending_action():
            return False

        intent = str(intent_data.get("intent"))
        confidence = float(intent_data.get("confidence", 0.0))
        lowered = user_text.strip().lower()
        word_count = len([word for word in lowered.split() if word])

        if intent == "unknown":
            return confidence < 0.7

        if intent == "clarification":
            return confidence < 0.75 and word_count <= 4

        if intent == "conversation":
            strong_conversation_markers = (
                "can you",
                "could you",
                "please",
                "explain",
                "prepare me",
                "help me",
                "tell me",
                "what",
                "why",
                "how",
                "who",
                "are you",
                "do you know",
                "i have",
            )
            if any(marker in lowered for marker in strong_conversation_markers):
                return False
            return confidence < 0.78 and word_count <= 5

        return False


if __name__ == "__main__":
    FridayAssistant().run()
