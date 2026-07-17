from __future__ import annotations

import re
from dataclasses import dataclass, field

from utils.helpers import normalize_whitespace


_FILLER_PHRASES = (
    "can you",
    "could you",
)

_LEADING_FILLER_WORDS = {
    "please",
    "just",
}

_PLATFORM_PHRASES = (
    "on youtube",
    "in google",
)

_PHONETIC_MAP = {
    "atoon": "cartoon",
    "chikri song": "chikri",
}

_GENERIC_MEDIA_WORDS = {"song", "music", "track", "video"}
_COMMAND_PREFIXES = (
    "open",
    "close",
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


@dataclass(frozen=True)
class NormalizedQuery:
    raw_text: str
    cleaned_text: str
    corrections: dict[str, str] = field(default_factory=dict)


class QueryNormalizer:
    def normalize(self, text: str | None) -> NormalizedQuery:
        raw_text = normalize_whitespace(text or "")
        if not raw_text:
            return NormalizedQuery(raw_text="", cleaned_text="")

        cleaned = raw_text.lower()
        corrections: dict[str, str] = {}

        cleaned = re.sub(r"[,\?!;:]+", " ", cleaned)
        cleaned = re.sub(r"\.(?!\w)", " ", cleaned)

        cleaned = self._strip_leading_fillers(cleaned, corrections)
        command_like = self._looks_command_like(cleaned)

        if command_like:
            for phrase in _PLATFORM_PHRASES:
                pattern = rf"\b{re.escape(phrase)}\b"
                if re.search(pattern, cleaned):
                    cleaned = re.sub(pattern, " ", cleaned)
                    corrections[phrase] = ""

            cleaned = re.sub(
                r"\b(search(?:\s+google)?|search\s+for|google|look\s+up|play|open|close|switch\s+to|read|create|delete|find|send|reply|remind(?:\s+me(?:\s+to|\s+after)?)?)\s+(a|the)\b",
                lambda match: f"{match.group(1)} ",
                cleaned,
                flags=re.IGNORECASE,
            )
            cleaned = re.sub(r"\b(for|about|to|with)\s+(a|the)\b", r"\1 ", cleaned, flags=re.IGNORECASE)

        tokens = normalize_whitespace(cleaned).split()

        deduped: list[str] = []
        for token in tokens:
            if deduped and deduped[-1] == token:
                continue
            deduped.append(token)

        if deduped and deduped[0] in _GENERIC_MEDIA_WORDS and len(deduped) > 1:
            while deduped and deduped[0] in _GENERIC_MEDIA_WORDS and len(deduped) > 1:
                deduped.pop(0)

        cleaned = " ".join(deduped)
        for original, replacement in _PHONETIC_MAP.items():
            pattern = rf"\b{re.escape(original)}\b"
            if re.search(pattern, cleaned):
                cleaned = re.sub(pattern, replacement, cleaned)
                corrections[original] = replacement

        cleaned = normalize_whitespace(cleaned).strip(" .")
        return NormalizedQuery(
            raw_text=raw_text,
            cleaned_text=cleaned,
            corrections=corrections,
        )

    def _strip_leading_fillers(self, text: str, corrections: dict[str, str]) -> str:
        cleaned = normalize_whitespace(text)
        changed = True
        while changed and cleaned:
            changed = False
            for phrase in _FILLER_PHRASES:
                pattern = rf"^{re.escape(phrase)}\b\s*"
                if re.search(pattern, cleaned):
                    cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
                    corrections[phrase] = ""
                    changed = True
            for word in _LEADING_FILLER_WORDS:
                pattern = rf"^{re.escape(word)}\b\s*"
                if re.search(pattern, cleaned):
                    cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
                    corrections[word] = ""
                    changed = True
            cleaned = normalize_whitespace(cleaned)
        return cleaned

    def _looks_command_like(self, text: str) -> bool:
        lowered = normalize_whitespace(text).lower()
        return any(lowered == prefix or lowered.startswith(f"{prefix} ") for prefix in _COMMAND_PREFIXES)
