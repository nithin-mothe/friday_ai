from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.entity_resolver import EntityResolver
from utils.helpers import normalize_whitespace


_TRAILING_NOISE = (
    "from the back",
    "now",
    "quickly",
)

_APP_VERB_PATTERN = re.compile(
    r"^(open|launch|start|close|quit|kill|switch to|bring up|focus)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EntityExtraction:
    kind: str | None
    value: str | None
    sanitized_text: str
    matched_phrase: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)


class EntityExtractor:
    def __init__(self) -> None:
        self.entity_resolver = EntityResolver()
        aliases = self.entity_resolver.app_aliases()
        self._alias_pairs = sorted(aliases.items(), key=lambda item: len(item[0]), reverse=True)

    def extract(self, text: str | None) -> EntityExtraction:
        cleaned = normalize_whitespace(text or "").lower()
        if not cleaned:
            return EntityExtraction(kind=None, value=None, sanitized_text="")

        sanitized = cleaned
        for noise in _TRAILING_NOISE:
            sanitized = re.sub(rf"\b{re.escape(noise)}\b", " ", sanitized, flags=re.IGNORECASE)
        sanitized = normalize_whitespace(sanitized)

        if not _APP_VERB_PATTERN.search(sanitized):
            return EntityExtraction(kind=None, value=None, sanitized_text=sanitized)

        for alias, canonical in self._alias_pairs:
            match = re.search(rf"\b{re.escape(alias)}\b", sanitized, flags=re.IGNORECASE)
            if not match:
                continue
            entity_text = canonical
            prefix = sanitized[: match.start()]
            sanitized_text = normalize_whitespace(f"{prefix}{entity_text}")
            return EntityExtraction(
                kind="app",
                value=canonical,
                sanitized_text=sanitized_text,
                matched_phrase=alias,
                metadata={"canonical": canonical},
            )

        return EntityExtraction(kind=None, value=None, sanitized_text=sanitized)
