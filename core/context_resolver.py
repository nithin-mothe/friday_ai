from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from utils.helpers import normalize_whitespace
from utils.logger import get_logger


logger = get_logger()


REFERENCE_PATTERN = re.compile(r"\b(it|that|this|them)\b", re.IGNORECASE)


@dataclass(frozen=True)
class ContextResolution:
    raw_text: str
    resolved_text: str
    replacements: dict[str, str] = field(default_factory=dict)


@dataclass
class ContextSnapshot:
    last_successful_intent: str | None = None
    last_app: str | None = None
    last_query: str | None = None
    last_media: str | None = None
    last_file_path: str | None = None
    last_file_name: str | None = None
    last_action_result: dict[str, Any] | None = None


class ContextResolver:
    def __init__(self) -> None:
        self.snapshot = ContextSnapshot()

    def resolve_input(self, user_text: str) -> ContextResolution:
        raw_text = normalize_whitespace(user_text)
        if not raw_text or not self._has_contextual_reference(raw_text):
            return ContextResolution(raw_text=raw_text, resolved_text=raw_text)

        lowered = raw_text.lower()
        file_path = self.snapshot.last_file_path
        file_context_active = self.snapshot.last_successful_intent in {
            "create_file",
            "read_file",
            "open_file",
            "locate_file",
            "find_file",
        } or any(marker in lowered for marker in ("file", "document", "created"))
        if file_path and file_context_active and self._has_contextual_reference(raw_text):
            if lowered.startswith("open "):
                resolved_text = f"open file {file_path}"
                replacements = {"reference": file_path}
                logger.info("Resolved file reference: raw=%s resolved=%s replacements=%s", raw_text, resolved_text, replacements)
                return ContextResolution(raw_text=raw_text, resolved_text=resolved_text, replacements=replacements)
            if lowered.startswith("read "):
                resolved_text = f"read file {file_path}"
                replacements = {"reference": file_path}
                logger.info("Resolved file reference: raw=%s resolved=%s replacements=%s", raw_text, resolved_text, replacements)
                return ContextResolution(raw_text=raw_text, resolved_text=resolved_text, replacements=replacements)
            if lowered.startswith("delete "):
                resolved_text = f"delete file {file_path}"
                replacements = {"reference": file_path}
                logger.info("Resolved file reference: raw=%s resolved=%s replacements=%s", raw_text, resolved_text, replacements)
                return ContextResolution(raw_text=raw_text, resolved_text=resolved_text, replacements=replacements)
            if lowered.startswith(("where ", "locate ", "find ")) and self.snapshot.last_file_name:
                resolved_text = f"locate file {file_path}"
                replacements = {"reference": file_path}
                logger.info("Resolved file location reference: raw=%s resolved=%s replacements=%s", raw_text, resolved_text, replacements)
                return ContextResolution(raw_text=raw_text, resolved_text=resolved_text, replacements=replacements)

        replacement_value = self._pick_reference_target(lowered)
        if not replacement_value:
            return ContextResolution(raw_text=raw_text, resolved_text=raw_text)

        resolved_text = re.sub(
            r"\b(?:about|for)\s+(it|that|this|them)\b",
            replacement_value,
            raw_text,
            flags=re.IGNORECASE,
        )
        resolved_text = REFERENCE_PATTERN.sub(replacement_value, resolved_text)
        replacements = {"reference": replacement_value}
        resolved_text = normalize_whitespace(resolved_text)
        logger.info("Resolved context references: raw=%s resolved=%s replacements=%s", raw_text, resolved_text, replacements)
        return ContextResolution(raw_text=raw_text, resolved_text=resolved_text, replacements=replacements)

    def _has_contextual_reference(self, text: str) -> bool:
        lowered = normalize_whitespace(text).lower()
        if not REFERENCE_PATTERN.search(lowered):
            return False
        explicit_patterns = (
            r"\b(?:about|for|with|to)\s+(?:it|that|this|them)\b",
            r"^(?:open|read|delete|locate|find|play|pause|resume|search|google|where|switch|close|focus)\b.*\b(?:it|that|this|them)\b",
            r"^(?:it|that|this|them)\b$",
            r"^(?:continue|explain|teach|tell me more)\s+(?:it|that|this)\b",
        )
        if any(re.search(pattern, lowered) for pattern in explicit_patterns):
            return True
        false_context_markers = (
            "features that",
            "things that",
            "work that",
            "task that",
            "the way that",
            "so that",
            "what are the",
            "what is the",
            "key difference",
        )
        if any(marker in lowered for marker in false_context_markers):
            return False
        return False

    def update(
        self,
        *,
        intent_data: dict[str, Any],
        action_result: dict[str, Any] | None,
    ) -> None:
        if not action_result or action_result.get("error"):
            return

        intent = str(intent_data.get("intent", "unknown"))
        parameters = dict(intent_data.get("parameters") or {})
        previous = self.snapshot
        self.snapshot = ContextSnapshot(
            last_successful_intent=intent,
            last_app=previous.last_app,
            last_query=previous.last_query,
            last_media=previous.last_media,
            last_file_path=previous.last_file_path,
            last_file_name=previous.last_file_name,
            last_action_result=dict(action_result),
        )
        if intent in {"open_app", "close_app", "switch_app"} and parameters.get("target"):
            self.snapshot.last_app = str(parameters["target"])
        if intent == "search_google" and parameters.get("query"):
            self.snapshot.last_query = str(parameters["query"])
        if intent in {"play_youtube", "youtube_play_another"} and parameters.get("query"):
            self.snapshot.last_media = str(parameters["query"])
        if intent in {"create_file", "read_file", "open_file", "locate_file", "delete_file"}:
            file_path = action_result.get("path") or parameters.get("path")
            if file_path:
                self.snapshot.last_file_path = str(file_path)
                self.snapshot.last_file_name = str(action_result.get("file_name") or parameters.get("path")).split("\\")[-1].split("/")[-1]

    def export(self) -> dict[str, Any]:
        return {
            "last_successful_intent": self.snapshot.last_successful_intent,
            "last_app": self.snapshot.last_app,
            "last_query": self.snapshot.last_query,
            "last_media": self.snapshot.last_media,
            "last_file_path": self.snapshot.last_file_path,
            "last_file_name": self.snapshot.last_file_name,
            "last_action_result": dict(self.snapshot.last_action_result or {}),
        }

    def _pick_reference_target(self, lowered_text: str) -> str | None:
        if any(marker in lowered_text for marker in ("open", "close", "switch", "focus")) and self.snapshot.last_app:
            return self.snapshot.last_app
        if any(marker in lowered_text for marker in ("search", "google", "look up")) and self.snapshot.last_query:
            return self.snapshot.last_query
        if any(marker in lowered_text for marker in ("play", "youtube", "next", "previous")) and self.snapshot.last_media:
            return self.snapshot.last_media
        if any(marker in lowered_text for marker in ("tell me more", "explain", "teach", "continue", "about")):
            return self.snapshot.last_query or self.snapshot.last_media or self.snapshot.last_app
        return None
