from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from config.settings import settings
from utils.helpers import safe_json_dumps
from utils.logger import get_logger


logger = get_logger()


class MemoryEngine:
    def __init__(self, db_path: str | None = None) -> None:
        settings.ensure_directories()
        self.db_path = str(settings.memory_db_path if db_path is None else db_path)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    user_text TEXT NOT NULL,
                    assistant_text TEXT NOT NULL,
                    intent_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
        self._prune_conversations()

    def save_interaction(
        self,
        *,
        user_text: str,
        assistant_text: str,
        intent_data: dict[str, Any],
    ) -> None:
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO conversations (timestamp, user_text, assistant_text, intent_json)
                VALUES (?, ?, ?, ?)
                """,
                (timestamp, user_text, assistant_text, safe_json_dumps(intent_data)),
            )
            conn.commit()
        self._prune_conversations()
        logger.info("Conversation stored in memory database.")

    def get_recent_interactions(self, limit: int | None = None) -> list[dict[str, Any]]:
        limit = limit or settings.memory_limit
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT timestamp, user_text, assistant_text, intent_json
                FROM conversations
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        interactions: list[dict[str, Any]] = []
        for row in reversed(rows):
            record = dict(row)
            try:
                record["intent_data"] = json.loads(record["intent_json"])
            except json.JSONDecodeError:
                record["intent_data"] = {}
            interactions.append(record)
        return interactions

    def set_preference(self, key: str, value: str) -> None:
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, value, timestamp),
            )
            conn.commit()
        logger.info("Preference updated: %s", key)

    def get_preference(self, key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM preferences WHERE key = ?",
                (key,),
            ).fetchone()
        return None if row is None else str(row["value"])

    def _prune_conversations(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                DELETE FROM conversations
                WHERE id NOT IN (
                    SELECT id FROM conversations
                    ORDER BY id DESC
                    LIMIT ?
                )
                """,
                (settings.max_memory_rows,),
            )
            conn.commit()
