from __future__ import annotations

import atexit
import os
import re
import time
from typing import Any

from actions.app_control import AppControl
from actions.file_actions import FileActions
from actions.reminder_actions import ReminderActions
from actions.system_control import SystemControl
from actions.system_monitor import SystemMonitor
from actions.web_actions import WebActions
from config.constants import DANGEROUS_INTENTS
from config.settings import settings
from core.action_validator import ActionValidator
from core.context_binder import ContextBinder
from core.context_manager import ContextManager
from core.command_parser import CommandParser
from core.confirmation_manager import ConfirmationManager
from core.conversation_router import ConversationRouter
from core.context_resolver import ContextResolver
from core.entity_extractor import EntityExtractor
from core.execution_manager import CLARIFY, EXECUTE, REJECT, ExecutionManager
from core.feature_registry import FeatureRegistry
from core.input_sanitizer import validate_input
from core.intent_corrector import IntentCorrector
from core.intent_engine import IntentEngine
from core.intent_state_manager import IntentStateManager
from core.memory_engine import MemoryEngine
from core.mode_manager import ModeManager
from core.query_normalizer import QueryNormalizer
from core.result_validator import ResultValidator
from core.response_manager import ResponseManager
from core.response_generator import ResponseGenerator
from core.startup_manager import StartupManager
from core.task_hub import TaskHub
from integrations.groq_client import GroqClient
from modules.whatsapp_controller import WhatsAppController
from modules.youtube_controller import YouTubeController
from ui.holographic_dashboard import HolographicDashboard
from utils.error_handler import ErrorHandler
from utils.logger import get_logger
from voice.listener import VoiceListener
from voice.speaker import Speaker
from voice.wake_word import WakeWordDetector


logger = get_logger()


class FridayAssistant:
    def __init__(self) -> None:
        settings.ensure_directories()
        self.task_hub = TaskHub()
        self.memory = MemoryEngine()
        self.context = ContextManager()
        self._load_user_preferences()
        self.groq = GroqClient()
        self.query_normalizer = QueryNormalizer()
        self.entity_extractor = EntityExtractor()
        self.intent_engine = IntentEngine(self.groq)
        self.intent_corrector = IntentCorrector()
        self.conversation_router = ConversationRouter()
        self.command_parser = CommandParser()
        self.confirmation_manager = ConfirmationManager()
        self.context_resolver = ContextResolver()
        self.context_binder = ContextBinder()
        self.intent_state_manager = IntentStateManager()
        self.action_validator = ActionValidator()
        self.execution_manager = ExecutionManager()
        self.mode_manager = ModeManager()
        self.feature_registry = FeatureRegistry()
        self.result_validator = ResultValidator()
        self.response_generator = ResponseGenerator(settings.personality_mode, self.groq)
        self.response_manager = ResponseManager()
        self.listener = VoiceListener(groq_client=self.groq)
        self.speaker = Speaker()
        self.wake_word = WakeWordDetector()
        self.app_control = AppControl()
        self.web_actions = WebActions()
        self.system_control = SystemControl()
        self.system_monitor = SystemMonitor()
        self.file_actions = FileActions()
        self.reminder_actions = ReminderActions()
        self.youtube_controller = YouTubeController()
        self.whatsapp_controller = WhatsAppController()
        self.startup_manager = StartupManager()
        self.error_handler = ErrorHandler()
        self.dashboard: HolographicDashboard | None = None
        self._paused_until = 0.0
        self._pause_message_spoken_at = 0.0
        self._quiet_failures = 0
        self._last_rate_limit_notice_at = 0.0
        self._running = True
        self._pid_path = settings.data_dir / "friday.pid"
        self._write_pid_file()
        self._start_dashboard()

    def run(self) -> None:
        self.task_hub.set_system_state("online", "FRIDAY is online and waiting for the boss.")
        self.task_hub.note_event(title="FRIDAY booted", status="ok", detail="Voice loop and dashboard are online.")
        self._speak("FRIDAY online.")
        time.sleep(0.3)
        while self._running:
            try:
                recent_context = self.memory.get_recent_interactions()
                logger.info("Listening...")
                self._refresh_pause_state()
                self.task_hub.set_system_state(
                    "sleeping" if self._is_paused() else "listening",
                    self._pause_detail() if self._is_paused() else "Listening for commands and monitoring tasks.",
                )
                spoken_text = self.listener.listen()
                if not spoken_text:
                    if self.listener.last_state.status == "rate_limited":
                        self._handle_rate_limit_pause()
                        continue
                    self._quiet_failures += 1
                    if self._quiet_failures == 1 or self._quiet_failures % 3 == 0:
                        self._speak("I didn't catch that. Can you repeat?")
                    continue
                self._quiet_failures = 0
                self._last_rate_limit_notice_at = 0.0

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
                    if self._is_paused() and has_wake_word:
                        response = self._resume_friday()
                        self._speak(response["message"])
                        continue
                    self.context.activate_follow_up_window()
                    if self.dashboard:
                        self.dashboard.request_show()
                    self._speak("I'm listening.")
                    continue

                if self._is_paused() and not self._is_resume_or_status_command(user_text):
                    self.task_hub.note_event(
                        title="Ignored command while deactivated",
                        status="ignored",
                        detail=user_text,
                        intent="pause_friday",
                    )
                    now = time.time()
                    if now - self._pause_message_spoken_at > 15:
                        self._speak(self._pause_detail())
                        self._pause_message_spoken_at = now
                    continue

                logger.info("Pipeline raw input: %s", user_text)
                self.task_hub.note_feed(role="boss", text=user_text)
                normalized_query = self.query_normalizer.normalize(user_text)
                logger.info(
                    "Pipeline query normalized: raw=%s cleaned=%s corrections=%s",
                    normalized_query.raw_text,
                    normalized_query.cleaned_text,
                    normalized_query.corrections,
                )
                validation = validate_input(
                    normalized_query.cleaned_text,
                    allow_confirmation=self.context.has_pending_action(),
                )
                if not validation["valid"]:
                    if validation["reason"] == "filler_only" and not self.context.has_pending_action():
                        logger.info("Ignoring filler speech without pending action: %s", user_text)
                        continue
                    if validation["reason"] == "filler_only" and self.context.has_pending_action():
                        pending_action = self.context.get_pending_action() or {}
                        self.context.activate_follow_up_window()
                        response = self.response_manager.clarification(
                            pending_action.get("clarification_question")
                            or "I still need that missing detail."
                        )
                        self._speak(response)
                        self.memory.save_interaction(
                            user_text=user_text,
                            assistant_text=response,
                            intent_data=pending_action or validation["intent_data"],
                        )
                        continue
                    logger.warning(
                        "Input validation rejected speech: reason=%s text=%s",
                        validation["reason"],
                        validation["text"],
                    )
                    intent_data = validation["intent_data"]
                    response = self.response_manager.clarification(
                        intent_data.get("clarification_question")
                    )
                    self.context.update_after_turn(intent_data)
                    self._speak(response or "I didn't catch that. Can you repeat?")
                    self.memory.save_interaction(
                        user_text=user_text,
                        assistant_text=response,
                        intent_data=intent_data,
                    )
                    continue

                user_text = validation["text"]
                extracted_entity = self.entity_extractor.extract(user_text)
                logger.info(
                    "Pipeline entity extracted: kind=%s value=%s matched=%s sanitized=%s",
                    extracted_entity.kind,
                    extracted_entity.value,
                    extracted_entity.matched_phrase,
                    extracted_entity.sanitized_text,
                )

                semantic_text = extracted_entity.sanitized_text or user_text
                resolution = self.context_resolver.resolve_input(semantic_text)
                user_text = resolution.resolved_text
                logger.info(
                    "Pipeline context resolved: validated=%s resolved=%s replacements=%s",
                    validation["text"],
                    user_text,
                    resolution.replacements,
                )
                self._capture_conversational_memory(user_text)
                command_parts = self.command_parser.split_compound(user_text)
                if len(command_parts) > 1:
                    self.task_hub.set_next_steps([f"Run compound part: {part}" for part in command_parts])
                    final_response = self._handle_compound_command(command_parts, recent_context)
                    self._speak(final_response)
                    self.memory.save_interaction(
                        user_text=validation["text"],
                        assistant_text=final_response,
                        intent_data={"intent": "compound_command", "parts": command_parts},
                    )
                    continue

                mode_decision = self.mode_manager.detect_mode(user_text)
                if self.mode_manager.should_switch_mode(
                    self.context.get_current_mode(),
                    mode_decision.mode,
                ):
                    self.context.set_current_mode(mode_decision.mode)
                if mode_decision.continuous_mode:
                    self.context.set_continuous_mode(True)

                intent_data: dict[str, Any] | None = None
                confirmation = self.confirmation_manager.resolve(
                    self.context.get_pending_action(),
                    user_text,
                )
                if confirmation.handled:
                    if confirmation.canceled:
                        self.context.clear_pending_action()
                        self.intent_state_manager.clear()
                        intent_data = confirmation.intent_data
                    elif confirmation.intent_data and not confirmation.message:
                        intent_data = confirmation.intent_data
                        self.intent_state_manager.clear()
                    else:
                        logger.info("Confirmation did not bind. Clearing pending intent before fresh classification.")
                        self.context.clear_pending_action()
                        self.intent_state_manager.note_failure()

                if intent_data is None:
                    binding = self.context_binder.bind(
                        self.context.get_pending_action(),
                        user_text,
                    )
                    if binding.handled and binding.intent_data is not None:
                        intent_data = binding.intent_data
                        logger.info(
                            "Pipeline context bound: intent=%s parsed_fields=%s parameters=%s",
                            intent_data.get("intent"),
                            binding.parsed_fields,
                            intent_data.get("parameters"),
                        )
                    elif self.context.has_pending_action():
                        logger.info("Pending action could not bind safely. Clearing stale intent.")
                        self.context.clear_pending_action()
                        self.intent_state_manager.note_failure()

                if intent_data is None:
                    routed_conversation = self.conversation_router.route(
                        user_text,
                        has_pending_action=self.context.has_pending_action(),
                        current_mode=self.context.get_current_mode(),
                        extracted_entity=extracted_entity,
                    )
                    if routed_conversation.handled and routed_conversation.intent_data is not None:
                        intent_data = routed_conversation.intent_data
                        logger.info(
                            "Pipeline conversation routed: reason=%s parameters=%s",
                            routed_conversation.reason,
                            intent_data.get("parameters"),
                        )

                if intent_data is None:
                    intent_data = self.intent_engine.classify(
                        user_text=user_text,
                        recent_context=recent_context,
                        pending_action=self.context.get_pending_action(),
                        extracted_entity=extracted_entity,
                    )
                correction = self.intent_corrector.correct(
                    user_text=user_text,
                    intent_data=intent_data,
                    extracted_entity=extracted_entity,
                )
                intent_data = correction.intent_data
                logger.info(
                    "Pipeline intent detected: intent=%s confidence=%.2f parameters=%s",
                    intent_data.get("intent"),
                    float(intent_data.get("confidence", 0.0)),
                    intent_data.get("parameters"),
                )
                if correction.changes:
                    logger.info("Pipeline intent corrected: changes=%s", correction.changes)

                action_validation = self.action_validator.validate(intent_data)
                intent_data = action_validation.intent_data
                logger.info(
                    "Pipeline action validation: valid=%s message=%s parameters=%s",
                    action_validation.valid,
                    action_validation.message,
                    intent_data.get("parameters"),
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

                execution_decision = self.execution_manager.decide(intent_data)
                logger.info(
                    "Pipeline execution decision: action=%s reason=%s message=%s",
                    execution_decision.action,
                    execution_decision.reason,
                    execution_decision.message,
                )
                if execution_decision.action == CLARIFY:
                    clarification_intent = {
                        **intent_data,
                        "requires_clarification": True,
                        "clarification_question": execution_decision.message or intent_data.get("clarification_question"),
                    }
                    self.intent_state_manager.activate(clarification_intent)
                    loop_decision = self.intent_state_manager.note_question(clarification_intent)
                    if loop_decision.cancel:
                        self.context.clear_pending_action()
                        response = self.response_manager.rejection(loop_decision.message)
                    else:
                        self.context.set_pending_action(clarification_intent)
                        response = self.response_manager.clarification(
                            clarification_intent.get("clarification_question")
                        )
                    self._speak(response)
                    self.memory.save_interaction(
                        user_text=user_text,
                        assistant_text=response,
                        intent_data=clarification_intent,
                    )
                    continue
                if execution_decision.action == REJECT:
                    response = self.response_manager.rejection(execution_decision.message)
                    self._speak(response)
                    self.memory.save_interaction(
                        user_text=user_text,
                        assistant_text=response,
                        intent_data=intent_data,
                    )
                    continue

                logger.info(
                    "Intent ready for execution: intent=%s confidence=%.2f parameters=%s",
                    intent_data.get("intent"),
                    float(intent_data.get("confidence", 0.0)),
                    intent_data.get("parameters"),
                )
                if not intent_data.get("requires_clarification"):
                    logger.info("Got it. Executing intent=%s", intent_data.get("intent"))
                activity_id = self._start_intent_activity(user_text, intent_data)
                action_result = self._handle_intent(intent_data)
                validated_result = self.result_validator.validate(intent_data, action_result)
                action_result = validated_result.result
                self._audit_action(intent_data, action_result)
                self._note_action_result(intent_data, action_result)
                self._finish_intent_activity(activity_id, action_result)
                logger.info("Pipeline execution result: valid=%s result=%s", validated_result.valid, action_result)

                follow_up_intent = None
                if intent_data.get("intent") in {"conversation", "clarification", "unknown"}:
                    response = self.response_generator.generate(
                        user_text=user_text,
                        intent_data=intent_data,
                        action_result=action_result,
                        recent_context=recent_context,
                        context_anchor={
                            **self.context.get_context_anchor(),
                            "resolver_memory": self.context_resolver.export(),
                        },
                    )
                elif action_result.get("follow_up"):
                    follow_up_intent = {
                        **intent_data,
                        "requires_clarification": True,
                        "clarification_question": action_result.get("follow_up"),
                    }
                    self.intent_state_manager.activate(follow_up_intent)
                    loop_decision = self.intent_state_manager.note_question(follow_up_intent)
                    if loop_decision.cancel:
                        self.context.clear_pending_action()
                        response = self.response_manager.rejection(loop_decision.message)
                        follow_up_intent = None
                    else:
                        self.context.set_pending_action(follow_up_intent)
                        response = self.response_manager.clarification(action_result.get("follow_up"))
                elif action_result.get("error"):
                    self.intent_state_manager.note_failure()
                    self.context.clear_pending_action()
                    response = self.response_manager.error(f"I hit a problem: {action_result['error']}")
                else:
                    self.intent_state_manager.clear()
                    response = self.response_manager.success(intent_data, action_result)

                self.context.update_behavioral_state(
                    user_text=user_text,
                    mode=mode_decision.mode,
                    continuous_mode=mode_decision.continuous_mode,
                    intent_data=intent_data,
                )
                if not action_result.get("error") and not action_result.get("follow_up"):
                    self.context_resolver.update(intent_data=intent_data, action_result=action_result)
                    resolver_snapshot = self.context_resolver.export()
                    self.context.remember_metadata(
                        last_file_path=resolver_snapshot.get("last_file_path"),
                        last_file_name=resolver_snapshot.get("last_file_name"),
                    )
                self.context.update_after_turn(follow_up_intent or intent_data)
                self._speak(response or "Done.")
                time.sleep(0.3)
                self.memory.save_interaction(
                    user_text=validation["text"],
                    assistant_text=response,
                    intent_data=follow_up_intent or intent_data,
                )
                if action_result.get("exit"):
                    logger.info("FRIDAY exiting after user request.")
                    break
            except KeyboardInterrupt:
                logger.info("FRIDAY stopped by user.")
                break
            except Exception as exc:
                self._speak(self.error_handler.handle("Main loop", exc))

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

        if intent == "exit_friday":
            self._running = False
            self.task_hub.set_system_state("stopping", "FRIDAY is going offline.")
            return {"message": "Going offline. You can start me again from run_friday_visible.ps1.", "exit": True}

        if intent == "pause_friday":
            return self._pause_friday(self._parameter(parameters, "value"))

        if intent == "resume_friday":
            return self._resume_friday()

        if intent == "status_friday":
            return {"message": self._status_snapshot_message()}

        if intent == "show_dashboard":
            if self.dashboard:
                self.dashboard.request_show()
            return {"message": "Showing the FRIDAY command center."}

        if intent == "enable_startup":
            return self.startup_manager.enable()

        if intent == "disable_startup":
            return self.startup_manager.disable()

        if intent == "startup_status":
            return self.startup_manager.status()

        if intent in DANGEROUS_INTENTS and intent_data.get("awaiting_confirmation"):
            question = self.response_manager.confirmation_request(intent.replace("_", " "))
            intent_data["requires_clarification"] = True
            intent_data["clarification_question"] = question
            self.context.set_pending_action(intent_data)
            return {"follow_up": question}

        if intent == "open_app":
            return self.app_control.open_app(self._parameter(parameters, "target"))

        if intent == "open_youtube":
            return self.youtube_controller.open_youtube()

        if intent == "close_app":
            return self.app_control.close_app(self._parameter(parameters, "target"))

        if intent == "switch_app":
            return self.app_control.switch_app(self._parameter(parameters, "target"))

        if intent == "list_running_apps":
            return self.app_control.list_running_apps()

        if intent == "search_google":
            return self.web_actions.google_search(self._parameter(parameters, "query"))

        if intent == "play_youtube":
            return self.youtube_controller.play(self._parameter(parameters, "query"))

        if intent == "youtube_control":
            return self.youtube_controller.control(self._parameter(parameters, "target"))

        if intent == "youtube_control_next":
            return self.youtube_controller.control("next")

        if intent == "youtube_play_another":
            return self.youtube_controller.play_another(self._parameter(parameters, "query"))

        if intent == "system_info":
            return self.system_monitor.get_system_info()

        if intent == "top_ram_app":
            return self.system_monitor.get_top_ram_app()

        if intent == "create_file":
            return self.file_actions.create_file(
                self._parameter(parameters, "path"),
                self._parameter(parameters, "content"),
            )

        if intent == "read_file":
            return self.file_actions.read_file(self._parameter(parameters, "path"))

        if intent == "open_file":
            return self.file_actions.open_file(self._parameter(parameters, "path"))

        if intent == "locate_file":
            return self.file_actions.locate_file(self._parameter(parameters, "path"))

        if intent == "delete_file":
            return self.file_actions.delete_file(self._parameter(parameters, "path"))

        if intent == "find_file":
            return self.file_actions.find_file(self._parameter(parameters, "query"))

        if intent == "open_last_downloaded_file":
            return self.file_actions.open_last_downloaded_file()

        if intent == "set_volume":
            return self.system_control.set_volume(self._parameter(parameters, "value"))

        if intent == "change_brightness":
            return self.system_control.change_brightness(self._parameter(parameters, "value"))

        if intent == "add_reminder":
            return self.reminder_actions.add_reminder(
                self._parameter(parameters, "value"),
                self._parameter(parameters, "content"),
            )

        if intent == "list_reminders":
            return self.reminder_actions.list_reminders()

        if intent == "send_whatsapp_message":
            return self.whatsapp_controller.send_message(
                self._parameter(parameters, "target"),
                self._parameter(parameters, "content"),
            )

        if intent == "reply_whatsapp_message":
            return self.whatsapp_controller.reply_last_message(
                self._parameter(parameters, "content")
            )

        if intent == "set_whatsapp_auto_reply":
            return self.whatsapp_controller.set_auto_reply(bool(self._parameter(parameters, "value")))

        if intent == "shutdown":
            return self.system_control.shutdown()

        if intent == "restart":
            return self.system_control.restart()

        if intent == "capabilities":
            return {"message": self.feature_registry.describe_capabilities()}

        if intent in {"conversation", "clarification", "unknown"}:
            return {"conversation_mode": True}

        return {"error": f"Unsupported intent: {intent}"}

    def _handle_compound_command(
        self,
        command_parts: list[str],
        recent_context: list[dict[str, Any]],
    ) -> str:
        messages: list[str] = []
        for part in command_parts:
            normalized = self.query_normalizer.normalize(part)
            extracted_entity = self.entity_extractor.extract(normalized.cleaned_text)
            semantic_text = extracted_entity.sanitized_text or normalized.cleaned_text
            resolution = self.context_resolver.resolve_input(semantic_text)
            resolved_part = resolution.resolved_text
            logger.info(
                "Compound command part: raw=%s cleaned=%s resolved=%s entity=%s",
                part,
                normalized.cleaned_text,
                resolved_part,
                extracted_entity.value,
            )
            intent_data = self.intent_engine.classify(
                user_text=resolved_part,
                recent_context=recent_context,
                pending_action=self.context.get_pending_action(),
                extracted_entity=extracted_entity,
            )
            correction = self.intent_corrector.correct(
                user_text=resolved_part,
                intent_data=intent_data,
                extracted_entity=extracted_entity,
            )
            intent_data = correction.intent_data
            intent_data = self.action_validator.validate(intent_data).intent_data
            execution_decision = self.execution_manager.decide(intent_data)
            if execution_decision.action != EXECUTE:
                if intent_data.get("intent") in {"clarification", "unknown"} and float(
                    intent_data.get("confidence", 0.0)
                ) < 0.5:
                    logger.info("Ignoring noisy compound fragment: %s", part)
                    continue
                messages.append(execution_decision.message or f"I need more detail for: {part}")
                continue
            activity_id = self._start_intent_activity(resolved_part, intent_data)
            result = self.result_validator.validate(intent_data, self._handle_intent(intent_data)).result
            self._audit_action(intent_data, result)
            self._note_action_result(intent_data, result)
            self._finish_intent_activity(activity_id, result)
            if result.get("error"):
                messages.append(str(result["error"]))
            else:
                messages.append(str(result.get("message") or "Done."))
            if not result.get("follow_up"):
                self.context_resolver.update(intent_data=intent_data, action_result=result)
        return " ".join(messages) if messages else "Done."

    def _parameter(self, parameters: dict[str, Any], key: str) -> Any:
        return parameters.get(key)

    def _speak(self, text: str | None) -> None:
        message = text or "Done."
        self.task_hub.note_feed(role="friday", text=message)
        self.speaker.speak(message)

    def _note_action_result(self, intent_data: dict[str, Any], action_result: dict[str, Any]) -> None:
        intent = str(intent_data.get("intent", "unknown"))
        if intent in {"conversation", "clarification", "unknown"}:
            return
        message = str(action_result.get("message") or action_result.get("error") or action_result.get("follow_up") or "")
        if not message:
            return
        role = "action"
        if intent in {"open_app", "close_app", "switch_app", "list_running_apps"}:
            role = "app"
        elif intent in {"create_file", "read_file", "open_file", "locate_file", "delete_file", "find_file", "open_last_downloaded_file"}:
            role = "file"
        self.task_hub.note_feed(role=role, text=message)

    def _start_dashboard(self) -> None:
        if not settings.enable_dashboard:
            return
        try:
            self.dashboard = HolographicDashboard(
                self.task_hub,
                on_pause=lambda minutes=None: self._pause_friday(minutes, speak=False),
                on_resume=lambda: self._resume_friday(speak=False),
                on_stop=self._stop_from_dashboard,
            )
            self.dashboard.start()
        except Exception:
            logger.exception("Failed to start FRIDAY dashboard.")
            self.dashboard = None

    def _start_intent_activity(self, user_text: str, intent_data: dict[str, Any]) -> str:
        intent = str(intent_data.get("intent", "unknown"))
        risk = "high" if intent in DANGEROUS_INTENTS else "normal"
        self.task_hub.set_next_steps(
            [
                f"Classified: {intent}",
                "Validate safety and required fields",
                "Execute selected tool",
                "Verify result and update memory",
            ]
        )
        return self.task_hub.start_activity(
            title=user_text,
            intent=intent,
            risk=risk,
            detail="Executing command.",
        )

    def _finish_intent_activity(self, activity_id: str, action_result: dict[str, Any]) -> None:
        if action_result.get("follow_up"):
            self.task_hub.finish_activity(
                activity_id,
                status="paused",
                detail=str(action_result["follow_up"]),
            )
            return
        if action_result.get("error"):
            self.task_hub.finish_activity(
                activity_id,
                status="error",
                detail=str(action_result["error"]),
            )
            return
        self.task_hub.finish_activity(
            activity_id,
            status="ok",
            detail=str(action_result.get("message") or "Done."),
        )

    def _pause_friday(self, minutes: Any = None, *, speak: bool = True) -> dict[str, str]:
        duration = self._coerce_pause_minutes(minutes)
        if duration is None:
            self._paused_until = float("inf")
            message = "FRIDAY is deactivated. Say Friday, resume to bring me back."
        else:
            self._paused_until = time.time() + duration * 60
            message = f"FRIDAY is deactivated for {duration} minutes. Say Friday, resume if you need me sooner."
        self.task_hub.set_system_state("sleeping", message)
        self.task_hub.note_event(title="FRIDAY deactivated", status="paused", detail=message, intent="pause_friday")
        if speak:
            self._pause_message_spoken_at = time.time()
        return {"message": message}

    def _resume_friday(self, *, speak: bool = True) -> dict[str, str]:
        self._paused_until = 0.0
        self._pause_message_spoken_at = 0.0
        message = "FRIDAY is active again."
        self.task_hub.set_system_state("online", message)
        self.task_hub.note_event(title="FRIDAY resumed", status="ok", detail=message, intent="resume_friday")
        if self.dashboard:
            self.dashboard.request_show()
        return {"message": message}

    def _stop_from_dashboard(self) -> None:
        self._running = False
        self.task_hub.set_system_state("stopping", "Stop requested from the command center.")
        self.task_hub.note_event(
            title="Stop requested",
            status="ok",
            detail="The voice loop will stop after the current listen cycle.",
            intent="exit_friday",
        )

    def _refresh_pause_state(self) -> None:
        if self._paused_until in (0.0, float("inf")):
            return
        if time.time() >= self._paused_until:
            self._paused_until = 0.0
            self.task_hub.set_system_state("online", "Temporary deactivation ended. FRIDAY is active.")
            self.task_hub.note_event(
                title="Temporary deactivation ended",
                status="ok",
                detail="FRIDAY resumed automatically.",
                intent="resume_friday",
            )

    def _is_paused(self) -> bool:
        return self._paused_until != 0.0

    def _pause_detail(self) -> str:
        if self._paused_until == float("inf"):
            return "FRIDAY is deactivated. Say Friday, resume to reactivate me."
        remaining = max(1, int((self._paused_until - time.time()) / 60) + 1)
        return f"FRIDAY is deactivated for about {remaining} more minutes. Say Friday, resume to reactivate me."

    def _is_resume_or_status_command(self, user_text: str) -> bool:
        lowered = user_text.lower().strip(" .,!?")
        return any(
            marker in lowered
            for marker in (
                "resume",
                "wake up",
                "activate",
                "status",
                "dashboard",
                "command center",
                "what are you doing",
            )
        )

    def _status_snapshot_message(self) -> str:
        snapshot = self.task_hub.snapshot()
        state = str(snapshot["system_state"])
        active = int(snapshot["active_count"])
        completed = int(snapshot["completed_count"])
        failed = int(snapshot["failed_count"])
        latest = snapshot["records"][0]["title"] if snapshot["records"] else "nothing yet"
        return (
            f"FRIDAY is {state}. Running tasks: {active}. Completed: {completed}. "
            f"Failed: {failed}. Latest activity: {latest}."
        )

    def _coerce_pause_minutes(self, value: Any) -> int | None:
        if value in (None, ""):
            return None
        try:
            return max(1, min(240, int(float(value))))
        except (TypeError, ValueError):
            return None

    def _write_pid_file(self) -> None:
        try:
            self._pid_path.write_text(str(os.getpid()), encoding="utf-8")
            atexit.register(self._remove_pid_file)
        except Exception:
            logger.exception("Failed to write FRIDAY pid file.")

    def _remove_pid_file(self) -> None:
        try:
            if self._pid_path.exists() and self._pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                self._pid_path.unlink()
        except Exception:
            logger.exception("Failed to remove FRIDAY pid file.")

    def _load_user_preferences(self) -> None:
        for key in ("preferred_name", "response_style"):
            value = self.memory.get_preference(key)
            if value:
                self.context.remember_metadata(**{key: value})
        boss_profile_summary = self.memory.summarize_boss_profile()
        if boss_profile_summary:
            self.context.remember_metadata(boss_profile_summary=boss_profile_summary)

    def _capture_conversational_memory(self, user_text: str) -> None:
        preferred_name = self._extract_preferred_name(user_text)
        if preferred_name:
            self.memory.set_preference("preferred_name", preferred_name)
            self.context.remember_metadata(preferred_name=preferred_name)

        response_style = self._extract_response_style(user_text)
        if response_style:
            self.memory.set_preference("response_style", response_style)
            self.context.remember_metadata(response_style=response_style)

        remembered_fact = self._extract_boss_fact(user_text)
        if remembered_fact:
            category, fact = remembered_fact
            self.memory.remember_fact(category=category, fact=fact)
            self.context.remember_metadata(
                boss_profile_summary=self.memory.summarize_boss_profile()
            )

    def _extract_preferred_name(self, user_text: str) -> str | None:
        patterns = (
            r"\bmy name is\s+(?P<name>[a-zA-Z][a-zA-Z .'-]{1,40})$",
            r"\bcall me\s+(?P<name>[a-zA-Z][a-zA-Z .'-]{1,40})$",
        )
        for pattern in patterns:
            match = re.search(pattern, user_text.strip(), flags=re.IGNORECASE)
            if match:
                name = re.sub(r"\s+", " ", match.group("name")).strip(" .,!?:;\"'")
                if name:
                    lowered = name.lower()
                    for suffix in (" please", " thanks", " thank you"):
                        if lowered.endswith(suffix):
                            name = name[: -len(suffix)].strip()
                            lowered = name.lower()
                    return name.title() if name.islower() else name
        return None

    def _extract_response_style(self, user_text: str) -> str | None:
        lowered = user_text.lower()
        if any(marker in lowered for marker in ("be more concise", "short answers", "keep it short", "reply shorter")):
            return "concise"
        if any(marker in lowered for marker in ("give more detail", "explain more", "more detailed", "go deeper")):
            return "detailed"
        if any(marker in lowered for marker in ("talk casually", "be friendly", "more conversational", "more human")):
            return "friendly conversational"
        return None

    def _extract_boss_fact(self, user_text: str) -> tuple[str, str] | None:
        text = re.sub(r"\s+", " ", user_text).strip(" .!?")
        patterns = (
            ("preference", r"\bremember that\s+(?P<fact>.+)$"),
            ("goal", r"\bmy goal is\s+(?P<fact>.+)$"),
            ("goal", r"\bour goal is\s+(?P<fact>.+)$"),
            ("project", r"\bthis project is\s+(?P<fact>.+)$"),
            ("project", r"\bi am building\s+(?P<fact>.+)$"),
            ("project", r"\bi'm building\s+(?P<fact>.+)$"),
            ("preference", r"\bi want friday to\s+(?P<fact>.+)$"),
        )
        for category, pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if not match:
                continue
            fact = match.group("fact").strip(" .,!?:;\"'")
            if 4 <= len(fact) <= 240:
                return category, fact
        return None

    def _audit_action(self, intent_data: dict[str, Any], action_result: dict[str, Any]) -> None:
        intent = str(intent_data.get("intent", "unknown"))
        if intent in {"conversation", "clarification", "unknown"}:
            return
        risk = "high" if intent in DANGEROUS_INTENTS else "normal"
        try:
            self.memory.save_action_audit(
                intent_data=intent_data,
                action_result=action_result,
                risk=risk,
            )
        except Exception:
            logger.exception("Failed to write action audit entry for intent=%s", intent)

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

    def _handle_rate_limit_pause(self) -> None:
        remaining = max(1, self.listener.last_state.retry_after_seconds)
        now = time.time()
        if self._last_rate_limit_notice_at == 0.0 or now - self._last_rate_limit_notice_at >= 20:
            self._speak(
                f"My speech service is temporarily busy. I will retry in about {remaining} seconds."
            )
            self._last_rate_limit_notice_at = now
        sleep_seconds = max(1, min(settings.rate_limit_poll_seconds, remaining))
        logger.info("Pausing listen loop for %s seconds while transcription backend recovers.", sleep_seconds)
        time.sleep(sleep_seconds)


if __name__ == "__main__":
    FridayAssistant().run()
