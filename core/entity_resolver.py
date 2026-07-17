from __future__ import annotations

from difflib import get_close_matches

from config.constants import APP_ALIASES
from utils.helpers import normalize_whitespace


class EntityResolver:
    def __init__(self) -> None:
        self._app_lookup: dict[str, str] = {}
        for canonical, aliases in APP_ALIASES.items():
            self._app_lookup[canonical] = canonical
            for alias in aliases:
                self._app_lookup[self._normalize(alias)] = canonical
        extra_aliases = {
            "chrome browser": "chrome",
            "google browser": "chrome",
            "google": "chrome",
            "vs": "vscode",
            "vs code editor": "vscode",
            "visual studio": "vscode",
            "file manager": "explorer",
            "folders": "explorer",
        }
        for alias, canonical in extra_aliases.items():
            self._app_lookup[self._normalize(alias)] = canonical

    def normalize_app(self, value: str | None) -> str | None:
        if not value:
            return None
        cleaned = self._normalize(value)
        if not cleaned:
            return None
        if cleaned in self._app_lookup:
            return self._app_lookup[cleaned]
        matches = get_close_matches(cleaned, list(self._app_lookup.keys()), n=1, cutoff=0.78)
        if matches:
            return self._app_lookup[matches[0]]
        return None

    def normalize_contact(self, value: str | None) -> str | None:
        if not value:
            return None
        return self._normalize(value)

    def app_aliases(self) -> dict[str, str]:
        return dict(self._app_lookup)

    def _normalize(self, value: str) -> str:
        return normalize_whitespace(value).lower().strip(" .,!?;:")
