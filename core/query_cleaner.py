from __future__ import annotations

import re

from utils.helpers import normalize_whitespace


class QueryCleaner:
    _LEADING_PATTERNS = {
        "search_google": (
            r"^(?:please\s+)?(?:search(?:\s+google)?|google|look\s+up)\s+(?:for\s+|about\s+)?",
        ),
        "play_youtube": (
            r"^(?:please\s+)?(?:play(?:\s+another)?|youtube|play\s+youtube|play\s+on\s+youtube)\s+",
        ),
        "youtube_play_another": (
            r"^(?:please\s+)?(?:play\s+another(?:\s+song|\s+one)?|change\s+the\s+song)\s+",
        ),
        "send_whatsapp_message": (
            r"^(?:please\s+)?send(?:\s+(?:a|the))?\s+message\s+to\s+[a-z0-9 _.-]+\s*",
        ),
    }

    _PLATFORM_SUFFIXES = (
        r"\bon youtube\b",
        r"\bin youtube\b",
        r"\bon google\b",
        r"\bin google\b",
        r"\bfrom youtube\b",
    )

    _NOISE_WORDS = {
        "please",
        "kindly",
        "just",
        "for me",
    }

    def clean(self, text: str | None, *, intent: str | None = None) -> str | None:
        if not text:
            return None

        lowered = normalize_whitespace(text).lower().strip(" .,!?;:")
        if not lowered:
            return None

        cleaned = lowered
        for noise_word in self._NOISE_WORDS:
            cleaned = re.sub(rf"\b{re.escape(noise_word)}\b", " ", cleaned)

        if intent:
            for pattern in self._LEADING_PATTERNS.get(intent, ()):
                cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)

        for suffix in self._PLATFORM_SUFFIXES:
            cleaned = re.sub(suffix, "", cleaned, flags=re.IGNORECASE)

        cleaned = re.sub(r"\b(?:about|regarding)\s+(it|this|that)\b", r"\1", cleaned, flags=re.IGNORECASE)
        cleaned = normalize_whitespace(cleaned).strip(" .,!?;:")

        if intent in {"play_youtube", "youtube_play_another"}:
            cleaned = self._clean_media_query(cleaned)
        elif intent == "search_google":
            cleaned = self._clean_search_query(cleaned)

        return cleaned or None

    def _clean_media_query(self, text: str) -> str:
        text = re.sub(r"\b(?:a|the|some)\b", " ", text)
        text = re.sub(r"\b(?:song|music|track)\s+(?:to|of|called|named)\b", "", text)
        text = re.sub(r"\b(?:play|another|one)\b", " ", text)
        text = normalize_whitespace(text).strip(" .,!?;:")
        return normalize_whitespace(text)

    def _clean_search_query(self, text: str) -> str:
        text = re.sub(r"\b(?:search|google|look up)\b", " ", text)
        text = re.sub(r"\b(?:for|about)\b", " ", text)
        return normalize_whitespace(text).strip(" .,!?;:")
