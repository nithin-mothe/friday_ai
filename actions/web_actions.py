from __future__ import annotations

import urllib.parse
import webbrowser

from utils.logger import get_logger


logger = get_logger()


class WebActions:
    def google_search(self, query: str | None) -> dict[str, str]:
        if not query:
            return {"error": "No search query was provided."}
        url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
        return self._open_url(url, f"Searching Google for {query}.")

    def play_youtube(self, query: str | None) -> dict[str, str]:
        if not query:
            return {"error": "No YouTube query was provided."}
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}"
        return self._open_url(url, f"Opening YouTube results for {query}.")

    def _open_url(self, url: str, message: str) -> dict[str, str]:
        logger.info("Opening URL: %s", url)
        try:
            opened = webbrowser.open_new_tab(url)
        except Exception as exc:
            logger.exception("Failed to open URL: %s", url)
            return {"error": f"Failed to open the browser: {exc}"}
        if not opened:
            logger.error("Browser reported failure while opening URL: %s", url)
            return {"error": "The browser did not acknowledge the request."}
        return {"message": message}
