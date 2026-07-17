from __future__ import annotations

import re
from typing import Any

from utils.helpers import normalize_whitespace


_FILLER_ONLY = {
    "uh",
    "um",
    "umm",
    "uhh",
    "hmm",
    "mmm",
    "ah",
    "oh",
    "okay",
    "ok",
}

_ACKNOWLEDGEMENT_ONLY = {
    "yes",
    "yeah",
    "yep",
    "sure",
    "confirm",
    "go ahead",
    "do it",
    "no",
    "nope",
}

_UNCLEAR_MARKERS = (
    "[inaudible]",
    "inaudible",
    "unclear",
    "background noise",
    "silence",
    "music",
    "noise",
)


def validate_input(text: str | None, *, allow_confirmation: bool = False) -> dict[str, Any]:
    """Validate a transcribed user utterance before intent classification."""
    cleaned = normalize_whitespace(text or "")
    lowered = cleaned.lower()
    normalized_phrase = lowered.strip(" .,!?")

    if not cleaned:
        return _invalid("empty")

    if any(marker in lowered for marker in _UNCLEAR_MARKERS):
        return _invalid("unclear_transcription", cleaned)

    words = re.findall(r"[a-zA-Z0-9']+", lowered)
    if not words:
        return _invalid("no_words", cleaned)

    if len(words) == 1 and words[0] in _FILLER_ONLY:
        return _invalid("filler_only", cleaned)

    if not allow_confirmation and normalized_phrase in _ACKNOWLEDGEMENT_ONLY:
        return _invalid("filler_only", cleaned)

    if len(cleaned) <= 2:
        return _invalid("too_short", cleaned)

    alpha_count = sum(character.isalpha() for character in cleaned)
    if alpha_count == 0:
        return _invalid("no_language_content", cleaned)

    repeated_word_ratio = _repeated_word_ratio(words)
    if len(words) >= 4 and repeated_word_ratio >= 0.75:
        return _invalid("repeated_noise", cleaned)

    if _looks_like_transcription_artifact(cleaned):
        return _invalid("transcription_artifact", cleaned)

    return {
        "valid": True,
        "text": cleaned,
        "reason": None,
        "intent_data": None,
    }


def clarification_intent(reason: str = "unclear_input") -> dict[str, Any]:
    return {
        "intent": "clarification",
        "confidence": 1.0,
        "source": "input_sanitizer",
        "parameters": {
            "target": None,
            "query": None,
            "path": None,
            "content": None,
            "value": None,
        },
        "requires_clarification": True,
        "missing_fields": [],
        "clarification_question": "I didn't catch that clearly. Can you repeat it?",
        "awaiting_confirmation": False,
        "validation": {
            "passed": False,
            "reason": reason,
            "parameter_score": 1.0,
        },
        "target": None,
        "query": None,
        "path": None,
        "content": None,
        "value": None,
    }


def _invalid(reason: str, text: str = "") -> dict[str, Any]:
    return {
        "valid": False,
        "text": text,
        "reason": reason,
        "intent_data": clarification_intent(reason),
    }


def _repeated_word_ratio(words: list[str]) -> float:
    if not words:
        return 0.0
    most_common = max(words.count(word) for word in set(words))
    return most_common / len(words)


def _looks_like_transcription_artifact(text: str) -> bool:
    compact = re.sub(r"\s+", "", text.lower())
    if len(compact) >= 8 and len(set(compact)) <= 2:
        return True
    return bool(re.search(r"(.)\1{7,}", compact))
