from __future__ import annotations

import urllib.parse
import time
import webbrowser

from core.query_cleaner import QueryCleaner
from utils.logger import get_logger


logger = get_logger()


class WebActions:
    def __init__(self) -> None:
        self.query_cleaner = QueryCleaner()

    def google_search(self, query: str | None) -> dict[str, str]:
        cleaned_query = self.query_cleaner.clean(query, intent="search_google")
        if not cleaned_query:
            return {"error": "No search query was provided."}
        url = f"https://www.google.com/search?q={urllib.parse.quote_plus(cleaned_query)}"
        return self._open_url(url, f"Searching Google for {cleaned_query}.")

    def play_youtube(self, query: str | None) -> dict[str, str]:
        cleaned_query = self.query_cleaner.clean(query, intent="play_youtube")
        if not cleaned_query:
            return {"error": "No YouTube query was provided."}
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(cleaned_query)}"
        return self._open_url(url, f"Opening YouTube results for {cleaned_query}.")

    def _open_url(self, url: str, message: str) -> dict[str, str]:
        logger.info("Opening URL: %s", url)
        for attempt in range(1, 3):
            try:
                opened = webbrowser.open_new_tab(url)
                if opened:
                    return {"message": message}
                logger.warning("Browser did not acknowledge URL attempt %s: %s", attempt, url)
            except Exception as exc:
                logger.warning("Open URL attempt %s failed for %s: %s", attempt, url, exc)
            time.sleep(0.3)
        try:
            import os

            os.startfile(url)
            return {"message": message}
        except Exception as exc:
            logger.exception("Failed to open URL with browser fallback: %s", url)
            return {"error": f"Failed to open the browser: {exc}"}
