from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from config.settings import settings
from utils.logger import get_logger


logger = get_logger()


class ReminderActions:
    def __init__(self, db_path: str | None = None) -> None:
        settings.ensure_directories()
        self.db_path = str(settings.data_dir / "reminders.db" if db_path is None else db_path)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.commit()

    def add_reminder(self, minutes: int | float | None, content: str | None = None) -> dict[str, str]:
        if minutes is None:
            return {"error": "No reminder time was provided."}
        delay_minutes = max(1, int(minutes))
        reminder_text = (content or "your reminder").strip()
        now = datetime.now(timezone.utc)
        due_at = now + timedelta(minutes=delay_minutes)
        for attempt in range(1, 3):
            try:
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT INTO reminders (content, due_at, created_at, completed)
                        VALUES (?, ?, ?, 0)
                        """,
                        (reminder_text, due_at.isoformat(), now.isoformat()),
                    )
                    conn.commit()
                logger.info("Reminder stored: minutes=%s content=%s", delay_minutes, reminder_text)
                return {"message": f"I will remind you in {delay_minutes} minutes: {reminder_text}."}
            except Exception as exc:
                logger.warning("Reminder insert attempt %s failed: %s", attempt, exc)
        return {"error": "Failed to save the reminder after retrying."}

    def list_reminders(self) -> dict[str, str]:
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT id, content, due_at
                    FROM reminders
                    WHERE completed = 0
                    ORDER BY due_at ASC
                    LIMIT 5
                    """
                ).fetchall()
        except Exception as exc:
            logger.exception("Failed to list reminders.")
            return {"error": f"Failed to read reminders: {exc}"}

        if not rows:
            return {"message": "You do not have any active reminders."}

        parts: list[str] = []
        for row in rows:
            due_at = self._format_due_time(str(row["due_at"]))
            parts.append(f"{row['content']} at {due_at}")
        return {"message": "Your reminders are: " + "; ".join(parts) + "."}

    def _format_due_time(self, value: str) -> str:
        try:
            parsed = datetime.fromisoformat(value)
            local_time = parsed.astimezone()
            return local_time.strftime("%I:%M %p").lstrip("0")
        except ValueError:
            return value
