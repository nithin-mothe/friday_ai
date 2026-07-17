from __future__ import annotations

import re
from typing import Any

from config.constants import DANGEROUS_INTENTS, INTENT_REQUIRED_FIELDS, SUPPORTED_INTENTS
from core.entity_resolver import EntityResolver
from core.query_cleaner import QueryCleaner
from integrations.groq_client import GroqClient
from utils.helpers import clamp, normalize_whitespace
from utils.logger import get_logger


logger = get_logger()


class IntentEngine:
    def __init__(self, groq_client: GroqClient | None) -> None:
        self.groq_client = groq_client
        self.query_cleaner = QueryCleaner()
        self.entity_resolver = EntityResolver()

    def classify(
        self,
        *,
        user_text: str,
        recent_context: list[dict[str, Any]] | None = None,
        pending_action: dict[str, Any] | None = None,
        extracted_entity: Any | None = None,
    ) -> dict[str, Any]:
        cleaned_text = normalize_whitespace(user_text)
        recent_context = recent_context or []
        rule_result = self._classify_with_rules(cleaned_text, extracted_entity=extracted_entity)
        if rule_result is not None:
            rule_result = self._apply_contextual_parameter_repair(rule_result, recent_context)
            rule_result = self._validate_parameters(rule_result)
            logger.info(
                "Intent matched by rule engine: intent=%s confidence=%.2f parameters=%s",
                rule_result["intent"],
                rule_result["confidence"],
                rule_result["parameters"],
            )
            return rule_result

        if self.groq_client is None:
            return self._classify_without_llm(cleaned_text)

        context_blob = self._build_context_blob(recent_context)
        system_prompt = """
You are FRIDAY's intent extraction engine.
Convert the user's latest utterance into exactly one JSON object.

Rules:
- Output valid JSON only. No prose, no markdown.
- Confidence must be a number from 0 to 1.
- Use one of these intents exactly:
  open_app, open_youtube, open_file, close_app, switch_app, list_running_apps, search_google,
  play_youtube, youtube_control, youtube_control_next, youtube_play_another, system_info, top_ram_app,
  create_file, read_file, locate_file, delete_file, find_file, open_last_downloaded_file,
  set_volume, change_brightness, add_reminder, list_reminders,
  send_whatsapp_message, reply_whatsapp_message, set_whatsapp_auto_reply,
  shutdown, restart, pause_friday, resume_friday, status_friday, show_dashboard,
  enable_startup, disable_startup, startup_status,
  capabilities, cancel_action, conversation, clarification, unknown
- Always use the schema exactly as shown below.
- Put extracted values only inside the "parameters" object.
- If the request is incomplete, set requires_clarification=true and include the exact missing parameter names.
- For dangerous actions (shutdown, restart, delete_file, close_app), set awaiting_confirmation=true.
- Keep unused parameter values null.

Schema:
{
  "intent": "string",
  "confidence": 0.0,
  "parameters": {
    "target": "string|null",
    "query": "string|null",
    "path": "string|null",
    "content": "string|null",
    "value": "number|null"
  },
  "requires_clarification": false,
  "missing_fields": [],
  "clarification_question": "string|null",
  "awaiting_confirmation": false
}
        """.strip()
        user_prompt = (
            f"Recent context:\n{context_blob}\n\n"
            f"Pending action:\n{pending_action or {}}\n\n"
            f"User message:\n{cleaned_text}"
        )
        try:
            raw = self.groq_client.infer_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.1,
            )
        except Exception as exc:
            if "rate limited" in str(exc).lower():
                logger.warning("LLM intent classification temporarily unavailable: %s", exc)
            else:
                logger.exception("LLM intent classification failed.")
            return self._classify_without_llm(cleaned_text, failure_reason=str(exc))

        normalized = self._normalize(raw)
        normalized["source"] = "llm"
        normalized = self._apply_conversation_heuristics(
            user_text=cleaned_text,
            normalized=normalized,
            pending_action=bool(pending_action),
        )
        normalized = self._apply_contextual_parameter_repair(normalized, recent_context)
        normalized = self._validate_parameters(normalized)
        logger.info(
            "Intent classified: intent=%s confidence=%.2f parameters=%s",
            normalized["intent"],
            normalized["confidence"],
            normalized["parameters"],
        )
        return normalized

    def _classify_with_rules(
        self,
        user_text: str,
        *,
        extracted_entity: Any | None = None,
    ) -> dict[str, Any] | None:
        lowered = user_text.lower().strip()
        plain = lowered.strip(" .,!?")
        if not plain:
            return None

        plain = self._strip_polite_command_prefix(plain)

        entity_kind = getattr(extracted_entity, "kind", None)
        entity_value = getattr(extracted_entity, "value", None)

        if plain in {"cancel", "stop", "never mind", "nevermind", "abort"}:
            return self._base_intent("cancel_action", 0.99, "rule")

        pause_match = re.search(
            r"\b(?:pause|deactivate|sleep|stand down|stop listening)(?:\s+friday)?(?:\s+(?:for|after)\s+)?(?P<minutes>\d{1,3})?\s*(?:minute|minutes|min|mins)?\b",
            plain,
        )
        if pause_match and any(marker in plain for marker in ("friday", "deactivate", "sleep", "stand down", "stop listening")):
            value = int(pause_match.group("minutes")) if pause_match.group("minutes") else None
            return self._base_intent("pause_friday", 0.98, "rule", parameters={"value": value})

        if plain in {
            "resume friday",
            "wake friday",
            "wake up friday",
            "activate friday",
            "friday resume",
            "friday wake up",
            "come back friday",
            "resume assistant",
            "activate assistant",
            "resume",
            "wake up",
            "activate",
        }:
            return self._base_intent("resume_friday", 0.99, "rule")

        if plain in {
            "show dashboard",
            "open dashboard",
            "show friday dashboard",
            "open friday dashboard",
            "show command center",
            "open command center",
            "show ui",
            "open ui",
        }:
            return self._base_intent("show_dashboard", 0.98, "rule")

        if plain in {
            "status friday",
            "friday status",
            "what are you doing",
            "what are you running",
            "how many tasks are running",
            "show status",
        }:
            return self._base_intent("status_friday", 0.98, "rule")

        if plain in {
            "enable startup",
            "enable friday startup",
            "start friday with windows",
            "open friday when laptop starts",
            "launch friday on startup",
        }:
            return self._base_intent("enable_startup", 0.97, "rule")

        if plain in {
            "disable startup",
            "disable friday startup",
            "do not start friday with windows",
            "stop friday startup",
        }:
            return self._base_intent("disable_startup", 0.97, "rule")

        if plain in {"startup status", "friday startup status", "is startup enabled"}:
            return self._base_intent("startup_status", 0.96, "rule")

        if plain in {
            "exit friday",
            "stop friday",
            "close friday",
            "quit friday",
            "friday exit",
            "friday stop",
            "go offline",
            "friday go offline",
            "stop listening friday",
            "stop assistant",
        }:
            return self._base_intent("exit_friday", 0.99, "rule")

        if self._contains_any(plain, ("what can you do", "your capabilities", "what are your features")):
            return self._base_intent("capabilities", 0.97, "rule")

        if entity_kind == "app" and entity_value:
            if plain.startswith(("open ", "launch ", "start ")):
                return self._base_intent("open_app", 0.98, "rule", parameters={"target": entity_value})
            if plain.startswith(("close ", "quit ", "kill ")):
                return self._base_intent("close_app", 0.97, "rule", parameters={"target": entity_value})
            if plain.startswith(("switch to ", "bring up ", "focus ")):
                return self._base_intent("switch_app", 0.97, "rule", parameters={"target": entity_value})

        if plain in {"next", "next one", "move next"}:
            return self._base_intent("youtube_control_next", 0.98, "rule")

        if plain in {
            "pause",
            "pause video",
            "pause song",
            "pause music",
            "resume",
            "resume video",
            "resume song",
            "resume music",
            "next",
            "next video",
            "next song",
            "previous",
            "previous video",
            "previous song",
            "go to previous one",
            "forward",
            "backward",
        }:
            target_map = {
                "pause video": "pause",
                "pause song": "pause",
                "pause music": "pause",
                "resume video": "resume",
                "resume song": "resume",
                "resume music": "resume",
                "next video": "next",
                "next song": "next",
                "previous video": "previous",
                "previous song": "previous",
                "go to previous one": "previous",
            }
            target = target_map.get(plain, plain)
            return self._base_intent("youtube_control", 0.96, "rule", parameters={"target": target})

        if plain in {
            "change the song",
            "change song",
            "change the music",
            "play another one",
            "play another song",
            "change the video",
        }:
            return self._base_intent("youtube_play_another", 0.95, "rule")

        another_match = re.match(r"^play another(?: song| one)?\s+(?P<query>.+)$", plain)
        if another_match:
            query = self.query_cleaner.clean(another_match.group("query"), intent="youtube_play_another")
            return self._base_intent("youtube_play_another", 0.94, "rule", parameters={"query": query})

        if re.search(r"\b(the running app|the running apps|show apps|show the apps|what's open|what is open)\b", plain):
            return self._base_intent("list_running_apps", 0.96, "rule")

        if self._contains_any(plain, ("what apps are running", "running apps", "what is running", "show running apps")):
            return self._base_intent("list_running_apps", 0.97, "rule")

        if self._contains_any(plain, ("which app uses most ram", "most ram", "top ram app")):
            return self._base_intent("top_ram_app", 0.96, "rule")

        if self._contains_any(
            plain,
            (
                "system info",
                "system status",
                "battery",
                "battery percentage",
                "ram usage",
                "disk usage",
                "read system status",
            ),
        ):
            return self._base_intent("system_info", 0.96, "rule")

        if self._contains_any(plain, ("shutdown", "shut down", "turn off computer", "power off")):
            return self._base_intent("shutdown", 0.97, "rule", awaiting_confirmation=True)

        if self._contains_any(plain, ("restart", "reboot")):
            return self._base_intent("restart", 0.97, "rule", awaiting_confirmation=True)

        reminder_match = re.search(r"\bremind me after\s+(\d{1,4})\s+(minute|minutes|min|mins)\b", plain)
        if reminder_match:
            minutes = int(reminder_match.group(1))
            content = normalize_whitespace(
                re.sub(r"\bremind me after\s+\d{1,4}\s+(minute|minutes|min|mins)\b", "", plain)
            ).removeprefix("to ").strip()
            return self._base_intent(
                "add_reminder",
                0.95,
                "rule",
                parameters={"value": minutes, "content": content or "your reminder"},
            )

        reminder_content_match = re.match(r"^remind me(?: to)?\s+(?P<content>.+)$", plain)
        if reminder_content_match:
            content = normalize_whitespace(reminder_content_match.group("content"))
            return self._base_intent(
                "add_reminder",
                0.93,
                "rule",
                parameters={"content": content or None, "value": None},
            )

        if self._contains_any(plain, ("what are my reminders", "list reminders", "my reminders")):
            return self._base_intent("list_reminders", 0.96, "rule")

        whatsapp_match = re.match(
            r"^send(?:\s+(?:a|the))?\s+message\s+to\s+(?P<target>[a-z0-9 _.-]+?)(?:\s+(?:saying|that says|with message)\s+(?P<content>.+))?$",
            plain,
        )
        if whatsapp_match:
            return self._base_intent(
                "send_whatsapp_message",
                0.95,
                "rule",
                parameters={
                    "target": self.entity_resolver.normalize_contact(whatsapp_match.group("target")),
                    "content": normalize_whitespace(whatsapp_match.group("content") or ""),
                },
            )

        if plain.startswith("reply to last message"):
            content = normalize_whitespace(plain.removeprefix("reply to last message"))
            return self._base_intent(
                "reply_whatsapp_message",
                0.94,
                "rule",
                parameters={"content": content or None},
            )

        if plain in {"auto reply on", "turn auto reply on", "whatsapp auto reply on"}:
            return self._base_intent("set_whatsapp_auto_reply", 0.95, "rule", parameters={"value": 1})

        if plain in {"auto reply off", "turn auto reply off", "whatsapp auto reply off"}:
            return self._base_intent("set_whatsapp_auto_reply", 0.95, "rule", parameters={"value": 0})

        close_match = re.match(r"^(close|quit|kill)\s+(?P<target>.+)$", plain)
        if close_match:
            return self._base_intent(
                "close_app",
                0.95,
                "rule",
                parameters={"target": self.entity_resolver.normalize_app(close_match.group("target"))},
            )

        switch_match = re.match(r"^(switch to|bring up|focus)\s+(?P<target>.+)$", plain)
        if switch_match:
            return self._base_intent(
                "switch_app",
                0.95,
                "rule",
                parameters={"target": self.entity_resolver.normalize_app(switch_match.group("target"))},
            )

        if self._contains_any(plain, ("open last downloaded file", "open latest download", "open last download")):
            return self._base_intent("open_last_downloaded_file", 0.96, "rule")

        file_search_match = re.match(r"^(find my file|find file|search file|search for file)\s*(?P<query>.*)$", plain)
        if file_search_match:
            query = normalize_whitespace(file_search_match.group("query"))
            return self._base_intent("find_file", 0.92 if query else 0.78, "rule", parameters={"query": query or None})

        file_command_map = {
            "create_file": r"^(create|make|add)\s+(?:a\s+)?file(?:\s+(?P<path>.+))?$",
            "read_file": r"^(read)\s+(?:the\s+)?file(?:\s+(?P<path>.+))$",
            "open_file": r"^(open)\s+(?:the\s+)?file(?:\s+(?P<path>.+))$",
            "delete_file": r"^(delete|remove)\s+(?:the\s+)?file(?:\s+(?P<path>.+))$",
        }
        for intent, pattern in file_command_map.items():
            match = re.match(pattern, plain)
            if match:
                path = normalize_whitespace(match.groupdict().get("path") or "")
                return self._base_intent(intent, 0.90 if path else 0.80, "rule", parameters={"path": path or None})

        locate_file_match = re.match(
            r"^(?:locate|where\s+is|where\s+can\s+i\s+open|find)\s+(?:the\s+)?file(?:\s+(?P<path>.+))$",
            plain,
        )
        if locate_file_match:
            path = normalize_whitespace(locate_file_match.groupdict().get("path") or "")
            return self._base_intent(
                "locate_file",
                0.92 if path else 0.78,
                "rule",
                parameters={"path": path or None},
            )

        open_match = re.match(r"^(open|launch|start)\s+(?P<target>.+)$", plain)
        if open_match:
            open_target = normalize_whitespace(open_match.group("target"))
            if open_target in {"youtube", "you tube"}:
                return self._base_intent("open_youtube", 0.97, "rule")
            target = self.entity_resolver.normalize_app(open_target)
            return self._base_intent("open_app", 0.97, "rule", parameters={"target": target})

        search_match = re.match(
            r"^(?:please\s+)?(?:search(?:\s+google)?|google|look up)\b(?P<query>.*)$",
            plain,
        )
        if search_match:
            query = self.query_cleaner.clean(search_match.group("query"), intent="search_google")
            return self._base_intent("search_google", 0.97 if query else 0.78, "rule", parameters={"query": query})

        if "on youtube" in plain or plain.startswith("play ") or plain.startswith("youtube"):
            youtube_query_match = re.match(r"^(?:play|youtube|play youtube|play on youtube)\b(?P<query>.*)$", plain)
            query = self.query_cleaner.clean(
                youtube_query_match.group("query") if youtube_query_match else plain,
                intent="play_youtube",
            )
            return self._base_intent("play_youtube", 0.95 if query else 0.79, "rule", parameters={"query": query})

        percent_value = self._extract_percent_value(plain)
        if self._contains_any(plain, ("volume", "sound")):
            return self._base_intent("set_volume", 0.94 if percent_value is not None else 0.80, "rule", parameters={"value": percent_value})

        if "brightness" in plain:
            return self._base_intent("change_brightness", 0.94 if percent_value is not None else 0.80, "rule", parameters={"value": percent_value})

        return None

    def _classify_without_llm(self, user_text: str, failure_reason: str | None = None) -> dict[str, Any]:
        lowered = user_text.lower().strip()
        if any(
            lowered.startswith(marker)
            for marker in (
                "what ",
                "why ",
                "how ",
                "who ",
                "which ",
                "explain",
                "teach",
                "tell me",
                "talk to me",
                "chat with me",
                "can we talk",
                "could we talk",
                "do you",
                "are you",
                "should i",
                "give me advice",
                "help me understand",
                "help me decide",
                "i'm wondering",
                "i wonder",
                "i feel",
                "i'm feeling",
                "i am feeling",
                "i think",
                "my name is",
                "call me",
                "want to",
            )
        ):
            return self._base_intent(
                "conversation",
                0.78,
                "heuristic",
                parameters={"content": user_text},
                validation_reason=failure_reason,
            )
        return self._base_intent(
            "clarification",
            0.35,
            "heuristic",
            parameters={"content": user_text},
            requires_clarification=True,
            clarification_question="Say that again a little more clearly.",
            validation_reason=failure_reason,
        )

    def _build_context_blob(self, recent_context: list[dict[str, Any]]) -> str:
        if not recent_context:
            return "No recent context."
        lines: list[str] = []
        for item in recent_context[-6:]:
            lines.append(f"User: {item.get('user_text', '')}\nAssistant: {item.get('assistant_text', '')}")
        return "\n---\n".join(lines)

    def _base_intent(
        self,
        intent: str,
        confidence: float,
        source: str,
        parameters: dict[str, Any] | None = None,
        *,
        requires_clarification: bool | None = None,
        clarification_question: str | None = None,
        awaiting_confirmation: bool = False,
        validation_reason: str | None = None,
    ) -> dict[str, Any]:
        normalized_parameters = {
            "target": None,
            "query": None,
            "path": None,
            "content": None,
            "value": None,
        }
        if parameters:
            normalized_parameters.update(parameters)
        normalized_parameters["value"] = self._coerce_value(normalized_parameters.get("value"))
        for field_name in ("target", "query", "path", "content"):
            normalized_parameters[field_name] = self._clean_string(
                normalized_parameters.get(field_name),
                field_name=field_name,
            )

        missing_fields = self._normalize_missing_fields(intent=intent, raw_missing_fields=[], parameters=normalized_parameters)
        if requires_clarification is None:
            requires_clarification = bool(missing_fields)
        if intent in DANGEROUS_INTENTS and not requires_clarification:
            awaiting_confirmation = True

        result = {
            "intent": intent if intent in SUPPORTED_INTENTS else "unknown",
            "confidence": float(clamp(confidence, 0.0, 1.0)),
            "source": source,
            "parameters": normalized_parameters,
            "requires_clarification": bool(requires_clarification),
            "missing_fields": missing_fields,
            "clarification_question": clarification_question or self._clarification_question(intent=intent, provided=None, missing_fields=missing_fields),
            "awaiting_confirmation": awaiting_confirmation,
            "validation": {
                "passed": not bool(missing_fields),
                "reason": validation_reason,
                "parameter_score": self._parameter_score(intent, normalized_parameters),
            },
            "target": normalized_parameters["target"],
            "query": normalized_parameters["query"],
            "path": normalized_parameters["path"],
            "content": normalized_parameters["content"],
            "value": normalized_parameters["value"],
        }
        return self._fuse_confidence(result)

    def _normalize(self, raw: dict[str, Any]) -> dict[str, Any]:
        intent = str(raw.get("intent", "unknown"))
        if intent not in SUPPORTED_INTENTS:
            intent = "unknown"

        raw_parameters = raw.get("parameters")
        if not isinstance(raw_parameters, dict):
            raw_parameters = {
                "target": raw.get("target"),
                "query": raw.get("query"),
                "path": raw.get("path"),
                "content": raw.get("content"),
                "value": raw.get("value"),
            }

        parameters = {
            "target": self._clean_string(raw_parameters.get("target"), field_name="target"),
            "query": self._clean_string(raw_parameters.get("query"), field_name="query"),
            "path": self._clean_string(raw_parameters.get("path"), field_name="path"),
            "content": self._clean_string(raw_parameters.get("content"), field_name="content"),
            "value": self._coerce_value(raw_parameters.get("value")),
        }
        parameters = self._repair_misplaced_parameters(intent, parameters)

        result = {
            "intent": intent,
            "confidence": float(clamp(float(raw.get("confidence", 0.0)), 0.0, 1.0)),
            "source": str(raw.get("source", "llm")),
            "parameters": parameters,
            "requires_clarification": bool(raw.get("requires_clarification", False)),
            "missing_fields": raw.get("missing_fields", []),
            "clarification_question": raw.get("clarification_question"),
            "awaiting_confirmation": bool(raw.get("awaiting_confirmation", False)),
            "target": parameters["target"],
            "query": parameters["query"],
            "path": parameters["path"],
            "content": parameters["content"],
            "value": parameters["value"],
        }
        return result

    def _validate_parameters(self, intent_data: dict[str, Any]) -> dict[str, Any]:
        intent = str(intent_data.get("intent", "unknown"))
        parameters = dict(intent_data.get("parameters") or {})

        if intent in {"open_app", "close_app", "switch_app"}:
            parameters["target"] = self.entity_resolver.normalize_app(parameters.get("target"))
        if intent == "send_whatsapp_message":
            parameters["target"] = self.entity_resolver.normalize_contact(parameters.get("target"))
        if intent in {"search_google", "play_youtube", "youtube_play_another"}:
            parameters["query"] = self.query_cleaner.clean(parameters.get("query"), intent=intent if intent != "youtube_play_another" else "youtube_play_another")
        if intent == "youtube_control":
            parameters["target"] = self._normalize_youtube_control(parameters.get("target"))

        intent_data["parameters"] = parameters
        intent_data["target"] = parameters.get("target")
        intent_data["query"] = parameters.get("query")
        intent_data["path"] = parameters.get("path")
        intent_data["content"] = parameters.get("content")
        intent_data["value"] = parameters.get("value")

        missing_fields = self._normalize_missing_fields(
            intent=intent,
            raw_missing_fields=intent_data.get("missing_fields"),
            parameters=parameters,
        )
        intent_data["missing_fields"] = missing_fields
        if missing_fields:
            intent_data["requires_clarification"] = True
            intent_data["clarification_question"] = self._clarification_question(
                intent=intent,
                provided=intent_data.get("clarification_question"),
                missing_fields=missing_fields,
            )
        else:
            intent_data["requires_clarification"] = False
            if intent in DANGEROUS_INTENTS:
                intent_data["awaiting_confirmation"] = True

        return self._fuse_confidence(intent_data)

    def _fuse_confidence(self, intent_data: dict[str, Any]) -> dict[str, Any]:
        intent = str(intent_data.get("intent", "unknown"))
        original_confidence = float(clamp(float(intent_data.get("confidence", 0.0)), 0.0, 1.0))
        parameters = intent_data.get("parameters") or {}
        parameter_score = self._parameter_score(intent, parameters)
        source = str(intent_data.get("source", "llm"))
        source_weight = 0.98 if source == "rule" else 0.88 if source == "llm" else 0.74

        if intent in {
            "conversation",
            "clarification",
            "unknown",
            "cancel_action",
            "system_info",
            "top_ram_app",
            "list_running_apps",
            "open_last_downloaded_file",
            "list_reminders",
            "capabilities",
            "open_youtube",
            "youtube_control_next",
            "pause_friday",
            "resume_friday",
            "status_friday",
            "show_dashboard",
            "enable_startup",
            "disable_startup",
            "startup_status",
        }:
            parameter_score = 1.0

        fused = original_confidence * 0.68 + parameter_score * 0.22 + source_weight * 0.10
        missing_fields = self._normalize_missing_fields(
            intent=intent,
            raw_missing_fields=intent_data.get("missing_fields"),
            parameters=parameters,
        )
        if missing_fields:
            fused = min(max(fused, 0.72), 0.84)
            intent_data["requires_clarification"] = True
            intent_data["missing_fields"] = missing_fields
        intent_data["confidence"] = float(clamp(round(fused, 3), 0.0, 1.0))
        intent_data["validation"] = {
            "passed": not bool(missing_fields),
            "reason": None if not missing_fields else "missing_required_parameters",
            "parameter_score": parameter_score,
            "original_confidence": original_confidence,
        }
        return intent_data

    def _parameter_score(self, intent: str, parameters: dict[str, Any]) -> float:
        required_fields = INTENT_REQUIRED_FIELDS.get(intent, ())
        if not required_fields:
            return 1.0
        supplied = sum(1 for field_name in required_fields if parameters.get(field_name) not in (None, ""))
        return supplied / len(required_fields)

    def _repair_misplaced_parameters(self, intent: str, parameters: dict[str, Any]) -> dict[str, Any]:
        fixed = dict(parameters)
        if intent == "open_app" and not fixed["target"] and fixed["query"]:
            fixed["target"] = fixed["query"]
            fixed["query"] = None
        if intent in {"search_google", "play_youtube", "youtube_play_another"} and not fixed["query"] and fixed["target"]:
            fixed["query"] = fixed["target"]
            fixed["target"] = None
        if intent in {"create_file", "read_file", "open_file", "locate_file", "delete_file"} and not fixed["path"]:
            if fixed["target"]:
                fixed["path"] = fixed["target"]
                fixed["target"] = None
            elif fixed["query"]:
                fixed["path"] = fixed["query"]
                fixed["query"] = None
        return fixed

    def _apply_conversation_heuristics(
        self,
        *,
        user_text: str,
        normalized: dict[str, Any],
        pending_action: bool,
    ) -> dict[str, Any]:
        lowered = user_text.lower()
        if pending_action:
            return normalized

        if normalized["intent"] in {"clarification", "unknown"} and lowered.startswith(
            ("what ", "why ", "how ", "who ", "which ", "explain", "tell me", "teach", "do you", "are you", "i'm wondering", "i wonder", "want to")
        ):
            normalized["intent"] = "conversation"
            normalized["parameters"]["content"] = user_text
            normalized["content"] = user_text
            normalized["requires_clarification"] = False
            normalized["missing_fields"] = []
            normalized["clarification_question"] = None
            normalized["confidence"] = max(float(normalized["confidence"]), 0.84)
        return normalized

    def _apply_contextual_parameter_repair(
        self,
        intent_data: dict[str, Any],
        recent_context: list[dict[str, Any]],
    ) -> dict[str, Any]:
        intent = str(intent_data.get("intent"))
        if intent not in {"search_google", "play_youtube", "youtube_play_another"}:
            return intent_data
        parameters = dict(intent_data.get("parameters") or {})
        query = parameters.get("query")
        if not query or not self._is_contextual_reference(query):
            return intent_data
        inferred_topic = self._extract_recent_topic(recent_context)
        if not inferred_topic:
            return intent_data
        parameters["query"] = inferred_topic
        intent_data["parameters"] = parameters
        intent_data["query"] = inferred_topic
        intent_data["confidence"] = max(float(intent_data.get("confidence", 0.0)), 0.94)
        return intent_data

    def _normalize_missing_fields(
        self,
        *,
        intent: str,
        raw_missing_fields: Any,
        parameters: dict[str, Any],
    ) -> list[str]:
        required_fields = list(INTENT_REQUIRED_FIELDS.get(intent, ()))
        normalized: list[str] = []
        if isinstance(raw_missing_fields, list):
            for item in raw_missing_fields:
                if isinstance(item, str) and item.strip().lower() in {"target", "query", "path", "content", "value"}:
                    normalized.append(item.strip().lower())
        if not normalized:
            for field_name in required_fields:
                if parameters.get(field_name) in (None, ""):
                    normalized.append(field_name)
        deduped: list[str] = []
        for field_name in normalized:
            if field_name not in deduped:
                deduped.append(field_name)
        return deduped

    def _clarification_question(
        self,
        *,
        intent: str,
        provided: Any,
        missing_fields: list[str],
    ) -> str | None:
        if isinstance(provided, str) and provided.strip():
            return provided.strip()
        if not missing_fields:
            return None
        field_name = missing_fields[0]
        prompt_map = {
            ("search_google", "query"): "What should I search for?",
            ("play_youtube", "query"): "What should I play?",
            ("youtube_play_another", "query"): "What should I play next?",
            ("open_app", "target"): "Which app should I open?",
            ("close_app", "target"): "Which app should I close?",
            ("switch_app", "target"): "Which app should I switch to?",
            ("set_volume", "value"): "What volume level should I use?",
            ("change_brightness", "value"): "What brightness level should I use?",
            ("create_file", "path"): "What file path should I create?",
            ("read_file", "path"): "Which file should I read?",
            ("open_file", "path"): "Which file should I open?",
            ("locate_file", "path"): "Which file should I locate?",
            ("delete_file", "path"): "Which file should I delete?",
            ("find_file", "query"): "What file should I look for?",
            ("add_reminder", "value"): "How many minutes from now?",
            ("add_reminder", "content"): "What should I remind you about?",
            ("send_whatsapp_message", "target"): "Who should I message?",
            ("send_whatsapp_message", "content"): "What should the message say?",
        }
        return prompt_map.get((intent, field_name), "I need one more detail.")

    def _clean_string(self, value: Any, *, field_name: str | None = None) -> str | None:
        if value is None:
            return None
        text = normalize_whitespace(str(value))
        if field_name in {"target", "query"}:
            text = text.strip(" ,.!?;:")
        return text or None

    def _strip_polite_command_prefix(self, text: str) -> str:
        command_starts = (
            "open",
            "launch",
            "start",
            "close",
            "quit",
            "switch",
            "focus",
            "search",
            "google",
            "look up",
            "play",
            "pause",
            "resume",
            "next",
            "previous",
            "set",
            "change",
            "find",
            "read",
            "create",
            "delete",
            "send",
            "reply",
            "remind",
            "locate",
            "shutdown",
            "restart",
            "deactivate",
            "sleep",
            "resume",
            "activate",
            "enable",
            "disable",
        )
        prefix_patterns = (
            r"^(?:please\s+)?(?:can|could|would)\s+you\s+(?:please\s+)?",
            r"^(?:please\s+)?(?:i\s+want\s+you\s+to|i\s+need\s+you\s+to|i\s+would\s+like\s+you\s+to)\s+",
            r"^(?:please\s+)?(?:would\s+you\s+mind|can\s+you\s+help\s+me)\s+",
        )
        gerund_map = {
            "opening": "open",
            "launching": "launch",
            "starting": "start",
            "closing": "close",
            "switching": "switch",
            "searching": "search",
            "googling": "google",
            "playing": "play",
            "pausing": "pause",
            "resuming": "resume",
            "setting": "set",
            "changing": "change",
            "finding": "find",
            "reading": "read",
            "creating": "create",
            "deleting": "delete",
            "sending": "send",
            "replying": "reply",
            "reminding": "remind",
            "locating": "locate",
        }

        for pattern in prefix_patterns:
            candidate = normalize_whitespace(re.sub(pattern, "", text)).strip()
            if candidate == text:
                continue
            first_word = candidate.split(" ", 1)[0] if candidate else ""
            if first_word in gerund_map:
                candidate = f"{gerund_map[first_word]} {candidate.removeprefix(first_word).strip()}".strip()
            if candidate.startswith(command_starts):
                return candidate
        return text

    def _coerce_value(self, value: Any) -> int | None:
        if value is None or value == "":
            return None
        try:
            return int(clamp(int(float(value)), 0, 100))
        except (TypeError, ValueError):
            return None

    def _extract_percent_value(self, text: str) -> int | None:
        number_match = re.search(r"\b(\d{1,3})\b", text)
        if number_match:
            return int(clamp(int(number_match.group(1)), 0, 100))
        word_values = {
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
            "mute": 0,
        }
        for word, value in word_values.items():
            if re.search(rf"\b{re.escape(word)}\b", text):
                return value
        return None

    def _normalize_youtube_control(self, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).lower().strip(" .,!?")
        mapping = {
            "pause video": "pause",
            "pause song": "pause",
            "resume video": "resume",
            "resume song": "resume",
            "previous one": "previous",
            "last song": "previous",
        }
        return mapping.get(text, text or None)

    def _contains_any(self, text: str, markers: tuple[str, ...]) -> bool:
        return any(marker in text for marker in markers)

    def _is_contextual_reference(self, query: str) -> bool:
        lowered = query.lower().strip(" .,!?")
        return lowered in {"it", "this", "that", "them", "about it", "about this", "about that"}

    def _extract_recent_topic(self, recent_context: list[dict[str, Any]]) -> str | None:
        for item in reversed(recent_context):
            intent_data = item.get("intent_data") or {}
            parameters = intent_data.get("parameters") or {}
            query = parameters.get("query")
            if query:
                return str(query)
        for item in reversed(recent_context):
            candidate = normalize_whitespace(str(item.get("user_text", ""))).strip(" ,.!?;:")
            if candidate:
                return candidate
        return None
