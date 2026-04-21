from __future__ import annotations

from typing import Any

from config.constants import DANGEROUS_INTENTS, INTENT_REQUIRED_FIELDS, SUPPORTED_INTENTS
from integrations.groq_client import GroqClient
from utils.helpers import clamp, normalize_whitespace
from utils.logger import get_logger


logger = get_logger()


class IntentEngine:
    def __init__(self, groq_client: GroqClient) -> None:
        self.groq_client = groq_client

    def classify(
        self,
        *,
        user_text: str,
        recent_context: list[dict[str, Any]] | None = None,
        pending_action: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        context_blob = self._build_context_blob(recent_context or [])
        pending_blob = pending_action or {}
        system_prompt = """
You are FRIDAY's intent extraction engine.
Convert the user's latest utterance into exactly one JSON object.

Rules:
- Output valid JSON only. No prose, no markdown.
- Confidence must be a number from 0 to 1.
- Use one of these intents exactly:
  open_app, search_google, play_youtube, system_info, create_file, read_file,
  delete_file, set_volume, change_brightness, shutdown, restart,
  cancel_action, conversation, clarification, unknown
- Always use the schema exactly as shown below.
- Put extracted values only inside the "parameters" object.
- If the request is incomplete, set requires_clarification=true and include the exact missing parameter names.
- For dangerous actions (shutdown, restart, delete_file), set awaiting_confirmation=true.
- If the message is a short answer to a prior assistant question, use "clarification".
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
            f"Pending action:\n{pending_blob}\n\n"
            f"User message:\n{normalize_whitespace(user_text)}"
        )
        raw = self.groq_client.infer_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.1,
        )
        normalized = self._normalize(raw)
        normalized = self._apply_conversation_heuristics(
            user_text=normalize_whitespace(user_text),
            normalized=normalized,
            pending_action=bool(pending_action),
        )
        logger.info(
            "Intent classified: intent=%s confidence=%.2f parameters=%s",
            normalized["intent"],
            normalized["confidence"],
            normalized["parameters"],
        )
        return normalized

    def _build_context_blob(self, recent_context: list[dict[str, Any]]) -> str:
        if not recent_context:
            return "No recent context."
        snippets: list[str] = []
        for item in recent_context[-6:]:
            snippets.append(
                f"User: {item.get('user_text', '')}\nAssistant: {item.get('assistant_text', '')}"
            )
        return "\n---\n".join(snippets)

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
            "target": self._clean_string(raw_parameters.get("target")),
            "query": self._clean_string(raw_parameters.get("query")),
            "path": self._clean_string(raw_parameters.get("path")),
            "content": self._clean_string(raw_parameters.get("content")),
            "value": self._coerce_value(raw_parameters.get("value")),
        }
        parameters = self._repair_misplaced_parameters(intent, parameters)

        confidence = float(clamp(float(raw.get("confidence", 0.0)), 0.0, 1.0))
        missing_fields = self._normalize_missing_fields(
            intent=intent,
            raw_missing_fields=raw.get("missing_fields"),
            parameters=parameters,
        )
        requires_clarification = bool(raw.get("requires_clarification", False) or missing_fields)
        awaiting_confirmation = bool(raw.get("awaiting_confirmation", False))
        if intent in DANGEROUS_INTENTS and not requires_clarification:
            awaiting_confirmation = True

        result = {
            "intent": intent,
            "confidence": confidence,
            "parameters": parameters,
            "requires_clarification": requires_clarification,
            "missing_fields": missing_fields,
            "clarification_question": self._clarification_question(
                intent=intent,
                provided=raw.get("clarification_question"),
                missing_fields=missing_fields,
            ),
            "awaiting_confirmation": awaiting_confirmation,
            "target": parameters["target"],
            "query": parameters["query"],
            "path": parameters["path"],
            "content": parameters["content"],
            "value": parameters["value"],
        }
        return result

    def _apply_conversation_heuristics(
        self,
        *,
        user_text: str,
        normalized: dict[str, Any],
        pending_action: bool,
    ) -> dict[str, Any]:
        lowered = user_text.lower()
        explicit_action_prefixes = (
            "open ",
            "search ",
            "search google",
            "google ",
            "play ",
            "play youtube",
            "set volume",
            "change brightness",
            "create file",
            "read file",
            "delete file",
            "shutdown",
            "restart",
        )
        conversational_markers = (
            "what ",
            "why ",
            "how ",
            "who ",
            "which ",
            "can you explain",
            "explain",
            "tell me about",
            "what do you think",
            "can you help me understand",
        )

        if pending_action:
            return normalized

        if normalized["intent"] == "search_google":
            if any(lowered.startswith(marker) for marker in conversational_markers):
                normalized["intent"] = "conversation"
                normalized["parameters"]["content"] = user_text
                normalized["content"] = user_text
                normalized["query"] = None
                normalized["parameters"]["query"] = None
                normalized["target"] = None
                normalized["parameters"]["target"] = None

        if normalized["intent"] in {"clarification", "unknown"}:
            if any(lowered.startswith(marker) for marker in conversational_markers):
                normalized["intent"] = "conversation"
                normalized["parameters"]["content"] = user_text
                normalized["content"] = user_text
                normalized["confidence"] = max(float(normalized["confidence"]), 0.88)

        if normalized["intent"] == "conversation":
            normalized["parameters"]["content"] = normalized["parameters"].get("content") or user_text
            normalized["content"] = normalized["parameters"]["content"]
            if any(lowered.startswith(prefix) for prefix in explicit_action_prefixes):
                return normalized
            normalized["requires_clarification"] = False
            normalized["missing_fields"] = []
            normalized["clarification_question"] = None

        return normalized

    def _repair_misplaced_parameters(
        self,
        intent: str,
        parameters: dict[str, Any],
    ) -> dict[str, Any]:
        fixed = dict(parameters)

        if intent == "open_app" and not fixed["target"] and fixed["query"]:
            fixed["target"] = fixed["query"]
            fixed["query"] = None

        if intent in {"search_google", "play_youtube"}:
            if not fixed["query"] and fixed["target"]:
                fixed["query"] = fixed["target"]
                fixed["target"] = None
            if fixed["query"]:
                lowered_query = fixed["query"].lower()
                empty_queries = {
                    "search google",
                    "google search",
                    "search on google",
                    "google",
                    "play youtube",
                    "youtube",
                    "play on youtube",
                }
                if lowered_query in empty_queries:
                    fixed["query"] = None

        if intent in {"create_file", "read_file", "delete_file"} and not fixed["path"]:
            if fixed["target"]:
                fixed["path"] = fixed["target"]
                fixed["target"] = None
            elif fixed["query"]:
                fixed["path"] = fixed["query"]
                fixed["query"] = None

        return fixed

    def _normalize_missing_fields(
        self,
        *,
        intent: str,
        raw_missing_fields: Any,
        parameters: dict[str, Any],
    ) -> list[str]:
        required_fields = list(INTENT_REQUIRED_FIELDS.get(intent, ()))
        supplied_missing = raw_missing_fields if isinstance(raw_missing_fields, list) else []
        normalized: list[str] = []

        for item in supplied_missing:
            if not isinstance(item, str):
                continue
            lowered = item.strip().lower()
            if lowered in {"target", "query", "path", "content", "value"}:
                normalized.append(lowered)
                continue
            if intent in {"search_google", "play_youtube"}:
                normalized.append("query")
            elif intent == "open_app":
                normalized.append("target")
            elif intent in {"create_file", "read_file", "delete_file"}:
                normalized.append("path")
            elif intent in {"set_volume", "change_brightness"}:
                normalized.append("value")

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
            ("search_google", "query"): "What should I search for on Google?",
            ("play_youtube", "query"): "What should I play on YouTube?",
            ("open_app", "target"): "Which application should I open?",
            ("create_file", "path"): "What file path should I create?",
            ("read_file", "path"): "Which file should I read?",
            ("delete_file", "path"): "Which file should I delete?",
            ("set_volume", "value"): "What volume level should I set, from 0 to 100?",
            ("change_brightness", "value"): "What brightness level should I set, from 0 to 100?",
        }
        return prompt_map.get((intent, field_name), "I need one more detail before I can continue.")

    def _clean_string(self, value: Any) -> str | None:
        if value is None:
            return None
        text = normalize_whitespace(str(value))
        return text or None

    def _coerce_value(self, value: Any) -> int | None:
        if value is None or value == "":
            return None
        try:
            return int(clamp(int(float(value)), 0, 100))
        except (TypeError, ValueError):
            return None
