from __future__ import annotations

from utils.logger import get_logger


logger = get_logger()


class ErrorHandler:
    def handle(self, label: str, exc: Exception) -> str:
        logger.exception("%s failed.", label)
        return "I hit a problem, but I am still running."
