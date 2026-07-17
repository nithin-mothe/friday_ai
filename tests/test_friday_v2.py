from __future__ import annotations

import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

from actions.file_actions import FileActions
from actions.app_control import AppControl
from config.settings import settings
from core.command_parser import CommandParser
from core.confirmation_manager import ConfirmationManager
from core.conversation_router import ConversationRouter
from core.context_binder import ContextBinder
from core.context_resolver import ContextResolver
from core.entity_extractor import EntityExtractor
from core.entity_resolver import EntityResolver
from core.execution_manager import EXECUTE, ExecutionManager
from core.context_manager import ContextManager
from core.input_sanitizer import validate_input
from core.intent_corrector import IntentCorrector
from core.intent_engine import IntentEngine
from core.intent_state_manager import IntentStateManager
from core.mode_manager import COMMAND_MODE, TEACHING_MODE, ModeManager
from core.query_cleaner import QueryCleaner
from core.query_normalizer import QueryNormalizer
from core.response_generator import ResponseGenerator
from core.response_manager import ResponseManager
from core.memory_engine import MemoryEngine
from core.task_hub import TaskHub
from integrations.groq_client import GroqClient
from main import FridayAssistant
from utils.helpers import safe_resolve_path
from modules.whatsapp_controller import WhatsAppController
from modules.youtube_controller import YouTubeController
from voice.listener import MicrophoneCandidate, VoiceListener
from voice.wake_word import WakeWordDetector


class FridayV2Tests(unittest.TestCase):
    def test_query_normalizer_and_intent_fix_noisy_search(self) -> None:
        normalizer = QueryNormalizer()
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        normalized = normalizer.normalize("search google for a atoon")
        result = engine.classify(user_text=normalized.cleaned_text)

        self.assertEqual(normalized.cleaned_text, "search google for cartoon")
        self.assertEqual(result["intent"], "search_google")
        self.assertEqual(result["parameters"]["query"], "cartoon")

    def test_entity_extractor_strips_noise_from_open_command(self) -> None:
        extraction = EntityExtractor().extract("open chrome from the back")

        self.assertEqual(extraction.kind, "app")
        self.assertEqual(extraction.value, "chrome")
        self.assertEqual(extraction.sanitized_text, "open chrome")

    def test_rule_based_open_chrome_intent(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="open chrome")
        decision = ExecutionManager().decide(result)

        self.assertEqual(result["intent"], "open_app")
        self.assertEqual(result["parameters"]["target"], "chrome")
        self.assertGreaterEqual(result["confidence"], 0.9)
        self.assertEqual(result["source"], "rule")
        self.assertEqual(decision.action, EXECUTE)

    def test_rule_based_open_chrome_ignores_punctuation(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="Open chrome.")

        self.assertEqual(result["intent"], "open_app")
        self.assertEqual(result["parameters"]["target"], "chrome")

    def test_rule_based_open_chrome_accepts_polite_human_phrase(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="Could you please open Chrome?")

        self.assertEqual(result["intent"], "open_app")
        self.assertEqual(result["parameters"]["target"], "chrome")

    def test_rule_based_open_google_maps_to_chrome(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="Open Google.")

        self.assertEqual(result["intent"], "open_app")
        self.assertEqual(result["parameters"]["target"], "chrome")

    def test_rule_based_stop_friday_exits_assistant(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="Stop Friday.")
        decision = ExecutionManager().decide(result)

        self.assertEqual(result["intent"], "exit_friday")
        self.assertEqual(decision.action, EXECUTE)

    def test_command_mode_detection_for_command(self) -> None:
        decision = ModeManager().detect_mode("open chrome")

        self.assertEqual(decision.mode, COMMAND_MODE)

    def test_rule_based_search_needs_follow_up(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="search google")

        self.assertEqual(result["intent"], "search_google")
        self.assertTrue(result["requires_clarification"])
        self.assertIn("query", result["missing_fields"])

    def test_compound_command_splits_open_youtube_and_play_song(self) -> None:
        parts = CommandParser().split_compound("open youtube and play song")
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        intents = [engine.classify(user_text=part)["intent"] for part in parts]

        self.assertEqual(parts, ["open youtube", "play song"])
        self.assertEqual(intents, ["open_youtube", "play_youtube"])

    def test_compound_command_does_not_split_noisy_song_phrase(self) -> None:
        parts = CommandParser().split_compound("play song, chikni chameli")

        self.assertEqual(parts, ["play song, chikni chameli"])

    def test_compound_command_does_not_split_plain_conversation(self) -> None:
        parts = CommandParser().split_compound(
            "documents spreadsheets videos to go through and the deadline is tomorrow"
        )

        self.assertEqual(parts, ["documents spreadsheets videos to go through and the deadline is tomorrow"])

    def test_context_resolver_handles_search_about_it(self) -> None:
        resolver = ContextResolver()
        resolver.update(
            intent_data={"intent": "search_google", "parameters": {"query": "AI tools"}},
            action_result={"message": "Searching Google for AI tools."},
        )

        resolution = resolver.resolve_input("search google about it")

        self.assertEqual(resolution.resolved_text, "search google AI tools")

    def test_context_resolver_maps_open_it_after_search(self) -> None:
        resolver = ContextResolver()
        resolver.update(
            intent_data={"intent": "open_app", "parameters": {"target": "chrome"}},
            action_result={"message": "Opening Chrome."},
        )

        resolution = resolver.resolve_input("open it")

        self.assertEqual(resolution.resolved_text, "open chrome")

    def test_context_resolver_maps_open_that_to_last_file(self) -> None:
        resolver = ContextResolver()
        resolver.update(
            intent_data={"intent": "create_file", "parameters": {"path": r"C:\Users\mothe\Desktop\portfolio website.txt"}},
            action_result={
                "message": "Created portfolio website.txt.",
                "path": r"C:\Users\mothe\Desktop\portfolio website.txt",
                "file_name": "portfolio website.txt",
            },
        )

        resolution = resolver.resolve_input("open that")

        self.assertEqual(
            resolution.resolved_text,
            r"open file C:\Users\mothe\Desktop\portfolio website.txt",
        )

    def test_context_resolver_maps_where_is_that_to_locate_file(self) -> None:
        resolver = ContextResolver()
        resolver.update(
            intent_data={"intent": "create_file", "parameters": {"path": r"C:\Users\mothe\Desktop\portfolio website.txt"}},
            action_result={
                "message": "Created portfolio website.txt.",
                "path": r"C:\Users\mothe\Desktop\portfolio website.txt",
                "file_name": "portfolio website.txt",
            },
        )

        resolution = resolver.resolve_input("where can i open that")

        self.assertEqual(
            resolution.resolved_text,
            r"locate file C:\Users\mothe\Desktop\portfolio website.txt",
        )

    def test_context_resolver_does_not_replace_relative_that_in_plain_question(self) -> None:
        resolver = ContextResolver()
        resolver.update(
            intent_data={"intent": "search_google", "parameters": {"query": "Narendra Modi"}},
            action_result={"message": "Searching Google for Narendra Modi."},
        )

        resolution = resolver.resolve_input("key difference between Jarvis and you what are the features that you are missing")

        self.assertEqual(
            resolution.resolved_text,
            "key difference between Jarvis and you what are the features that you are missing",
        )

    def test_context_resolves_pending_search_query(self) -> None:
        context = ContextManager()
        context.set_pending_action(
            {
                "intent": "search_google",
                "confidence": 0.72,
                "parameters": {
                    "target": None,
                    "query": None,
                    "path": None,
                    "content": None,
                    "value": None,
                },
                "requires_clarification": True,
                "missing_fields": ["query"],
                "clarification_question": "What should I search for on Google?",
                "awaiting_confirmation": False,
            }
        )

        result = context.try_resolve_with_pending("AI tools")

        self.assertIsNotNone(result)
        self.assertEqual(result["intent"], "search_google")
        self.assertEqual(result["parameters"]["query"], "AI tools")
        self.assertFalse(result["requires_clarification"])

    def test_context_binder_accepts_numeric_brightness(self) -> None:
        pending = {
            "intent": "change_brightness",
            "confidence": 0.72,
            "parameters": {"target": None, "query": None, "path": None, "content": None, "value": None},
            "requires_clarification": True,
            "missing_fields": ["value"],
            "clarification_question": "What brightness level should I set?",
            "awaiting_confirmation": False,
        }

        result = ContextBinder().bind(pending, "80")

        self.assertTrue(result.handled)
        self.assertEqual(result.intent_data["parameters"]["value"], 80)
        self.assertFalse(result.intent_data["requires_clarification"])

    def test_context_binder_completes_reminder_without_loop(self) -> None:
        pending = {
            "intent": "add_reminder",
            "confidence": 0.84,
            "parameters": {
                "target": None,
                "query": None,
                "path": None,
                "content": "drink water",
                "value": None,
            },
            "requires_clarification": True,
            "missing_fields": ["value"],
            "clarification_question": "After how many minutes?",
            "awaiting_confirmation": False,
        }

        result = ContextBinder().bind(pending, "after one minute")

        self.assertTrue(result.handled)
        self.assertEqual(result.intent_data["parameters"]["content"], "drink water")
        self.assertEqual(result.intent_data["parameters"]["value"], 1)
        self.assertFalse(result.intent_data["requires_clarification"])

    def test_context_confirms_shutdown(self) -> None:
        context = ContextManager()
        context.set_pending_action(
            {
                "intent": "shutdown",
                "confidence": 0.95,
                "parameters": {
                    "target": None,
                    "query": None,
                    "path": None,
                    "content": None,
                    "value": None,
                },
                "requires_clarification": True,
                "missing_fields": [],
                "clarification_question": "Please confirm by saying yes or cancel.",
                "awaiting_confirmation": True,
            }
        )

        result = context.try_resolve_with_pending("yes go ahead")

        self.assertIsNotNone(result)
        self.assertEqual(result["intent"], "shutdown")
        self.assertFalse(result["awaiting_confirmation"])
        self.assertFalse(result["requires_clarification"])

    def test_dangerous_action_always_requires_explicit_confirmation(self) -> None:
        assistant = FridayAssistant.__new__(FridayAssistant)
        assistant.context = ContextManager()
        assistant.response_manager = ResponseManager()

        result = assistant._handle_intent(
            {
                "intent": "shutdown",
                "confidence": 0.99,
                "parameters": {"target": None, "query": None, "path": None, "content": None, "value": None},
                "requires_clarification": False,
                "missing_fields": [],
                "clarification_question": None,
                "awaiting_confirmation": True,
            }
        )

        self.assertIn("Confirm shutdown", result["follow_up"])
        self.assertTrue(assistant.context.has_pending_action())

    def test_friday_control_intents_for_pause_resume_dashboard_and_status(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        self.assertEqual(engine.classify(user_text="deactivate friday for 10 minutes")["intent"], "pause_friday")
        self.assertEqual(engine.classify(user_text="resume friday")["intent"], "resume_friday")
        self.assertEqual(engine.classify(user_text="show dashboard")["intent"], "show_dashboard")
        self.assertEqual(engine.classify(user_text="status friday")["intent"], "status_friday")

    def test_friday_pause_resume_and_status_snapshot(self) -> None:
        assistant = FridayAssistant.__new__(FridayAssistant)
        assistant.task_hub = TaskHub()
        assistant.dashboard = None
        assistant._paused_until = 0.0
        assistant._pause_message_spoken_at = 0.0

        paused = assistant._pause_friday(5)
        status = assistant._status_snapshot_message()
        resumed = assistant._resume_friday()

        self.assertIn("deactivated for 5 minutes", paused["message"])
        self.assertIn("Running tasks", status)
        self.assertIn("active again", resumed["message"])
        self.assertFalse(assistant._is_paused())

    def test_task_hub_tracks_running_and_finished_activities(self) -> None:
        hub = TaskHub()
        activity_id = hub.start_activity(title="build startup plan", intent="conversation")
        running = hub.snapshot()
        hub.finish_activity(activity_id, status="ok", detail="Done")
        finished = hub.snapshot()

        self.assertEqual(running["active_count"], 1)
        self.assertEqual(finished["active_count"], 0)
        self.assertEqual(finished["completed_count"], 1)

    def test_confirmation_manager_executes_yes_without_loop(self) -> None:
        pending = {
            "intent": "shutdown",
            "confidence": 0.75,
            "parameters": {"target": None, "query": None, "path": None, "content": None, "value": None},
            "requires_clarification": True,
            "missing_fields": [],
            "clarification_question": "Are you sure?",
            "awaiting_confirmation": True,
        }

        result = ConfirmationManager().resolve(pending, "yes")

        self.assertTrue(result.handled)
        self.assertFalse(result.intent_data["awaiting_confirmation"])
        self.assertFalse(result.intent_data["requires_clarification"])

    def test_read_system_status_executes_immediately(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="read system status")
        decision = ExecutionManager().decide(result)

        self.assertEqual(result["intent"], "system_info")
        self.assertEqual(decision.action, EXECUTE)

    def test_input_sanitizer_rejects_noise(self) -> None:
        result = validate_input("umm")

        self.assertFalse(result["valid"])
        self.assertEqual(result["intent_data"]["intent"], "clarification")

    def test_input_sanitizer_ignores_ack_without_pending_action(self) -> None:
        result = validate_input("Yeah.", allow_confirmation=False)

        self.assertFalse(result["valid"])
        self.assertEqual(result["reason"], "filler_only")

    def test_input_sanitizer_allows_ack_for_pending_confirmation(self) -> None:
        result = validate_input("Yeah.", allow_confirmation=True)

        self.assertTrue(result["valid"])

    def test_query_normalizer_preserves_meaningful_articles_in_conversation(self) -> None:
        result = QueryNormalizer().normalize("What is the thing? Do you know about Friday?")

        self.assertEqual(result.cleaned_text, "what is the thing do you know about friday")

    def test_query_cleaner_cleans_noisy_youtube_query(self) -> None:
        result = QueryCleaner().clean("play a song to kri on youtube", intent="play_youtube")

        self.assertEqual(result, "kri")

    def test_entity_resolver_normalizes_file_explorer(self) -> None:
        self.assertEqual(EntityResolver().normalize_app("file explorer"), "explorer")

    def test_conversation_router_routes_explain_request(self) -> None:
        route = ConversationRouter().route(
            "Explain me about Java.",
            has_pending_action=False,
            current_mode="CONVERSATION_MODE",
            extracted_entity=None,
        )

        self.assertTrue(route.handled)
        self.assertEqual(route.intent_data["intent"], "conversation")

    def test_conversation_router_routes_social_question(self) -> None:
        route = ConversationRouter().route(
            "How do you rate yourself?",
            has_pending_action=False,
            current_mode="CONVERSATION_MODE",
            extracted_entity=None,
        )

        self.assertTrue(route.handled)
        self.assertEqual(route.intent_data["intent"], "conversation")

    def test_conversation_router_routes_emotional_human_phrase(self) -> None:
        route = ConversationRouter().route(
            "I feel stuck with this project.",
            has_pending_action=False,
            current_mode="CONVERSATION_MODE",
            extracted_entity=None,
        )

        self.assertTrue(route.handled)
        self.assertEqual(route.intent_data["intent"], "conversation")

    def test_conversation_router_keeps_polite_action_as_command(self) -> None:
        route = ConversationRouter().route(
            "Can you please open chrome?",
            has_pending_action=False,
            current_mode="CONVERSATION_MODE",
            extracted_entity=None,
        )

        self.assertFalse(route.handled)

    def test_conversation_router_routes_who_question_as_conversation(self) -> None:
        route = ConversationRouter().route(
            "Who is Narendra Modi?",
            has_pending_action=False,
            current_mode="CONVERSATION_MODE",
            extracted_entity=None,
        )

        self.assertTrue(route.handled)
        self.assertEqual(route.intent_data["intent"], "conversation")

    def test_conversation_router_routes_teaching_about_followup(self) -> None:
        route = ConversationRouter().route(
            "about oops",
            has_pending_action=False,
            current_mode=TEACHING_MODE,
            extracted_entity=None,
        )

        self.assertTrue(route.handled)
        self.assertEqual(route.reason, "teaching_followup")

    def test_context_keeps_follow_up_window_after_conversation(self) -> None:
        context = ContextManager()

        context.update_after_turn({"intent": "conversation"})

        self.assertTrue(context.can_accept_without_wake_word())

    def test_response_generator_remembers_name_reply(self) -> None:
        response = ResponseGenerator(groq_client=None).generate(
            user_text="My name is mohit",
            intent_data={"intent": "conversation"},
            action_result={"conversation_mode": True},
            recent_context=[],
            context_anchor={"metadata": {}},
        )

        self.assertIn("Mohit", response)

    def test_response_generator_reports_boss_profile_memory(self) -> None:
        response = ResponseGenerator(groq_client=None).generate(
            user_text="What do you remember about me?",
            intent_data={"intent": "conversation"},
            action_result={"conversation_mode": True},
            recent_context=[],
            context_anchor={"metadata": {"boss_profile_summary": "Boss profile: goal=build FRIDAY into a startup"}},
        )

        self.assertIn("build FRIDAY into a startup", response)

    def test_memory_engine_remembers_boss_facts_and_audits_actions(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp_dir:
            memory = MemoryEngine(db_path=str(Path(temp_dir) / "memory.db"))
            memory.remember_fact(category="goal", fact="build FRIDAY into a startup")
            memory.save_action_audit(
                intent_data={"intent": "open_app", "parameters": {"target": "chrome"}},
                action_result={"message": "Opening Chrome."},
            )

            summary = memory.summarize_boss_profile()
            audit = memory.get_recent_action_audit()

        self.assertIn("build FRIDAY into a startup", summary or "")
        self.assertEqual(audit[0]["intent"], "open_app")

    def test_response_generator_has_local_apple_fallback_when_groq_blocked(self) -> None:
        class BlockedGroq:
            def complete_text(self, **_: object) -> str:
                raise RuntimeError("Groq says this API organization is restricted.")

        response = ResponseGenerator(groq_client=BlockedGroq()).generate(  # type: ignore[arg-type]
            user_text="Why apple is healthy?",
            intent_data={"intent": "conversation"},
            action_result={"conversation_mode": True},
            recent_context=[],
            context_anchor={"metadata": {}},
        )

        self.assertIn("apples are healthy", response.lower())
        self.assertIn("organization_restricted", response)

    def test_response_generator_direct_capabilities_are_human_friendly(self) -> None:
        response = ResponseGenerator(groq_client=None).generate(
            user_text="What can you do?",
            intent_data={"intent": "conversation"},
            action_result={"conversation_mode": True},
            recent_context=[],
            context_anchor={"metadata": {}},
        )

        self.assertIn("open and switch apps", response.lower())
        self.assertIn("speak naturally", response.lower())

    def test_groq_client_upgrades_deprecated_llama_31_70b_model(self) -> None:
        client = GroqClient(api_key="test-key", model="llama-3.1-70b-versatile")

        self.assertEqual(client.requested_model, "llama-3.1-70b-versatile")
        self.assertEqual(client.model, "llama-3.3-70b-versatile")

    def test_teaching_mode_continuous_explanation(self) -> None:
        decision = ModeManager().detect_mode("teach regression step by step and don't stop")
        context = ContextManager()
        context.update_behavioral_state(
            user_text="teach regression step by step and don't stop",
            mode=decision.mode,
            continuous_mode=decision.continuous_mode,
            intent_data={"intent": "conversation"},
        )

        anchor = context.get_context_anchor()
        self.assertEqual(decision.mode, TEACHING_MODE)
        self.assertTrue(anchor["continuous_mode"])
        self.assertEqual(anchor["current_goal"], "continuous_explanation")

    def test_wake_word_strips_trailing_phrase(self) -> None:
        detector = WakeWordDetector()

        result = detector.strip_wake_word("Open chrome Friday.")

        self.assertEqual(result, "Open chrome")

    def test_wake_word_does_not_strip_topic_mention(self) -> None:
        detector = WakeWordDetector()

        self.assertFalse(detector.is_wake_word_present("Do you know about Friday?"))
        self.assertEqual(detector.strip_wake_word("Do you know about Friday?"), "Do you know about Friday")

    @patch("pyautogui.press")
    def test_pause_video_control_uses_keyboard(self, press_mock) -> None:
        result = YouTubeController().control("pause")

        press_mock.assert_called_with("k")
        self.assertIn("Paused", result["message"])

    def test_next_one_maps_to_fast_media_intent(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="next one")
        decision = ExecutionManager().decide(result)

        self.assertEqual(result["intent"], "youtube_control_next")
        self.assertEqual(decision.action, EXECUTE)

    @patch.object(YouTubeController, "_trigger_next_video", return_value={"message": "Next video."})
    def test_play_another_song_uses_next_when_context_exists(self, next_mock) -> None:
        controller = YouTubeController()
        controller.current_song = "existing song"
        controller.current_media_state = "ACTIVE"

        result = controller.play_another(None)

        next_mock.assert_called_once()
        self.assertIn("Next", result["message"])

    @patch("webbrowser.open_new_tab")
    @patch("pyautogui.press")
    def test_send_message_to_nikhil_uses_contact(self, press_mock, browser_mock) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp_dir:
            contacts = Path(temp_dir) / "contacts.json"
            contacts.write_text('{"Nikhil": "910000000000"}', encoding="utf-8")
            controller = WhatsAppController(contacts_path=contacts)

            result = controller.send_message("Nikhil.", "hello")

        self.assertIn("nikhil", result["message"].lower())
        self.assertTrue(browser_mock.called)

    def test_rule_based_running_app_phrase_executes(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="The running app.")

        self.assertEqual(result["intent"], "list_running_apps")
        self.assertGreaterEqual(result["confidence"], 0.9)

    def test_rule_based_send_a_message_requires_content(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="Send a message to Nikhil.")

        self.assertEqual(result["intent"], "send_whatsapp_message")
        self.assertEqual(result["parameters"]["target"], "nikhil")
        self.assertTrue(result["requires_clarification"])
        self.assertIn("content", result["missing_fields"])

    def test_play_song_xyz_uses_cleaned_query(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text="play a song to kri on youtube")

        self.assertEqual(result["intent"], "play_youtube")
        self.assertEqual(result["parameters"]["query"], "kri")

    def test_open_file_explorer_maps_to_open_app(self) -> None:
        normalizer = QueryNormalizer()
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]
        extractor = EntityExtractor()

        normalized = normalizer.normalize("open file explorer")
        extraction = extractor.extract(normalized.cleaned_text)
        result = engine.classify(user_text=extraction.sanitized_text, extracted_entity=extraction)

        self.assertEqual(result["intent"], "open_app")
        self.assertEqual(result["parameters"]["target"], "explorer")

    def test_open_file_intent_maps_correctly(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text=r"open file C:\Users\mothe\Desktop\portfolio website.txt")

        self.assertEqual(result["intent"], "open_file")
        self.assertEqual(
            str(result["parameters"]["path"]).lower(),
            r"C:\Users\mothe\Desktop\portfolio website.txt".lower(),
        )

    def test_locate_file_intent_maps_correctly(self) -> None:
        engine = IntentEngine(groq_client=None)  # type: ignore[arg-type]

        result = engine.classify(user_text=r"locate file C:\Users\mothe\Desktop\portfolio website.txt")

        self.assertEqual(result["intent"], "locate_file")
        self.assertEqual(
            str(result["parameters"]["path"]).lower(),
            r"C:\Users\mothe\Desktop\portfolio website.txt".lower(),
        )

    def test_intent_corrector_converts_read_file_explorer_to_open_app(self) -> None:
        corrected = IntentCorrector().correct(
            user_text="read file explorer",
            intent_data={
                "intent": "read_file",
                "confidence": 0.78,
                "parameters": {
                    "target": None,
                    "query": None,
                    "path": "explorer",
                    "content": None,
                    "value": None,
                },
                "requires_clarification": False,
                "missing_fields": [],
                "clarification_question": None,
                "awaiting_confirmation": False,
            },
            extracted_entity=SimpleNamespace(kind="app", value="explorer"),
        )

        self.assertEqual(corrected.intent_data["intent"], "open_app")
        self.assertEqual(corrected.intent_data["parameters"]["target"], "explorer")

    def test_intent_state_manager_clears_after_unrelated_followup(self) -> None:
        manager = IntentStateManager()
        manager.activate({"intent": "add_reminder", "clarification_question": "After how many minutes?"})

        decision = manager.note_failure()

        self.assertTrue(decision.cancel)
        self.assertIsNone(manager.state.active_intent)

    def test_intent_state_manager_cancels_repeated_clarification(self) -> None:
        manager = IntentStateManager()
        reminder_question = {
            "intent": "add_reminder",
            "clarification_question": "After how many minutes?",
        }

        manager.activate(reminder_question)
        first = manager.note_question(reminder_question)
        second = manager.note_question(reminder_question)

        self.assertFalse(first.cancel)
        self.assertTrue(second.cancel)

    @patch("psutil.wait_procs", return_value=([], []))
    def test_close_file_explorer_works(self, wait_mock) -> None:
        class FakeProcess:
            def terminate(self) -> None:
                return None

            def kill(self) -> None:
                return None

        control = AppControl()
        with patch.object(control, "_matching_processes", side_effect=[[FakeProcess()], []]):
            result = control.close_app("file explorer")

        self.assertIn("Closed explorer", result["message"])

    @patch.object(VoiceListener, "_build_device_candidates", return_value=[MicrophoneCandidate(index=None, name="default")])
    @patch.object(VoiceListener, "_filter_usable_candidates", new=lambda self, candidates: candidates)
    def test_listener_skips_capture_during_rate_limit(self, _) -> None:
        listener = VoiceListener(groq_client=SimpleNamespace())  # type: ignore[arg-type]

        with patch.object(listener, "_is_transcription_cooling_down", return_value=True), \
             patch.object(listener, "_rate_limit_remaining_seconds", return_value=12), \
             patch.object(listener, "_open_microphone") as open_mock:
            result = listener.listen()

        self.assertIsNone(result)
        self.assertEqual(listener.last_state.status, "rate_limited")
        self.assertEqual(listener.last_state.retry_after_seconds, 12)
        open_mock.assert_not_called()

    @patch.object(VoiceListener, "_build_device_candidates", return_value=[MicrophoneCandidate(index=None, name="default")])
    @patch.object(VoiceListener, "_filter_usable_candidates", new=lambda self, candidates: candidates)
    def test_listener_uses_google_fallback_after_groq_rate_limit(self, _) -> None:
        original_engine = settings.recognition_engine
        original_fallback = settings.fallback_recognition_engine
        object.__setattr__(settings, "recognition_engine", "groq")
        object.__setattr__(settings, "fallback_recognition_engine", "google")
        groq = SimpleNamespace(
            is_rate_limited=lambda: False,
            rate_limit_remaining_seconds=lambda: 0,
        )
        try:
            listener = VoiceListener(groq_client=groq)  # type: ignore[arg-type]
            fake_audio = object()

            with patch.object(listener, "_open_microphone", return_value=object()), \
                 patch.object(listener, "_close_microphone"), \
                 patch.object(listener.recognizer, "adjust_for_ambient_noise"), \
                 patch.object(listener.recognizer, "listen", return_value=fake_audio), \
                 patch.object(listener, "_audio_rms", return_value=1200), \
                 patch.object(
                     listener,
                     "_recognize_with_engine",
                     side_effect=[
                         RuntimeError("Groq is temporarily rate limited. Try again in about 9 seconds."),
                         "open chrome",
                     ],
                 ):
                result = listener.listen()
        finally:
            object.__setattr__(settings, "recognition_engine", original_engine)
            object.__setattr__(settings, "fallback_recognition_engine", original_fallback)

        self.assertEqual(result, "open chrome")
        self.assertEqual(listener.last_state.status, "ok")

    def test_safe_path_rejects_outside_allowed_roots(self) -> None:
        with self.assertRaises(PermissionError):
            safe_resolve_path(r"C:\Windows\system32\drivers\etc\hosts")

    def test_file_action_create_read_delete(self) -> None:
        actions = FileActions()
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp_dir:
            target = Path(temp_dir) / "friday_test.txt"

            created = actions.create_file(str(target), "hello friday")
            read = actions.read_file(str(target))
            deleted = actions.delete_file(str(target))

        self.assertIn("Created", created["message"])
        self.assertIn("hello friday", read["message"])
        self.assertIn("Deleted", deleted["message"])

    def test_file_action_locate_file(self) -> None:
        actions = FileActions()
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp_dir:
            target = Path(temp_dir) / "friday_test.txt"
            target.write_text("hello friday", encoding="utf-8")

            result = actions.locate_file(str(target))

        self.assertIn(str(target), result["message"])


if __name__ == "__main__":
    unittest.main()
