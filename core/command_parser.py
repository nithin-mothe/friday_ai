from __future__ import annotations

import re

from utils.helpers import normalize_whitespace


COMMAND_STARTERS = (
    "open",
    "launch",
    "start",
    "close",
    "switch",
    "focus",
    "show",
    "list",
    "search",
    "google",
    "play",
    "pause",
    "resume",
    "next",
    "previous",
    "forward",
    "backward",
    "set",
    "change",
    "find",
    "read",
    "create",
    "delete",
    "send",
    "reply",
    "remind",
    "shutdown",
    "restart",
)


class CommandParser:
    def split_compound(self, user_text: str) -> list[str]:
        cleaned = normalize_whitespace(user_text)
        if not cleaned:
            return []
        parts = self._split_on_connectors(cleaned)
        if len(parts) <= 1:
            return [cleaned]
        return [self._repair_fragment(part, index, parts) for index, part in enumerate(parts)]

    def _split_on_connectors(self, cleaned: str) -> list[str]:
        parts = [
            normalize_whitespace(part)
            for part in re.split(r"\s+(?:and|then)\s+", cleaned, flags=re.IGNORECASE)
            if normalize_whitespace(part)
        ]
        if len(parts) > 1 and all(self._looks_like_command_fragment(part) for part in parts):
            return parts

        comma_parts = [
            normalize_whitespace(part)
            for part in cleaned.split(",")
            if normalize_whitespace(part)
        ]
        if len(comma_parts) <= 1:
            return [cleaned]
        if all(self._looks_like_command_fragment(part) for part in comma_parts):
            return comma_parts
        return [cleaned]

    def _repair_fragment(self, part: str, index: int, parts: list[str]) -> str:
        lowered = part.lower()
        if index > 0 and lowered.startswith("search "):
            return part
        if index > 0 and lowered.startswith("play "):
            return part
        if index > 0 and lowered in {"pause", "resume", "next", "previous", "forward", "backward"}:
            return part
        return part

    def _looks_like_command_fragment(self, part: str) -> bool:
        lowered = part.lower()
        return any(lowered == starter or lowered.startswith(f"{starter} ") for starter in COMMAND_STARTERS)
