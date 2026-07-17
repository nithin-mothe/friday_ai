from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from collections.abc import Iterator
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

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as conn:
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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS remembered_facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    fact TEXT NOT NULL,
                    source TEXT NOT NULL,
                    importance INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS action_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    intent TEXT NOT NULL,
                    risk TEXT NOT NULL,
                    status TEXT NOT NULL,
                    parameters_json TEXT NOT NULL,
                    result_json TEXT NOT NULL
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
        with self._connection() as conn:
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
        with self._connection() as conn:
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

    def get_recent_context(self, n: int = 5) -> str:
        interactions = self.get_recent_interactions(limit=n)
        if not interactions:
            return "No recent context."
        context_lines: list[str] = []
        for item in interactions[-n:]:
            context_lines.append(
                f"User: {item.get('user_text', '')}\nAssistant: {item.get('assistant_text', '')}"
            )
        return "\n---\n".join(context_lines)

    def set_preference(self, key: str, value: str) -> None:
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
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
        with self._connection() as conn:
            row = conn.execute(
                "SELECT value FROM preferences WHERE key = ?",
                (key,),
            ).fetchone()
        return None if row is None else str(row["value"])

    def remember_fact(
        self,
        *,
        category: str,
        fact: str,
        source: str = "conversation",
        importance: int = 1,
    ) -> None:
        cleaned_category = category.strip().lower() or "general"
        cleaned_fact = " ".join(fact.strip().split())
        if not cleaned_fact:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            existing = conn.execute(
                """
                SELECT id, importance FROM remembered_facts
                WHERE lower(category) = lower(?) AND lower(fact) = lower(?)
                LIMIT 1
                """,
                (cleaned_category, cleaned_fact),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE remembered_facts
                    SET updated_at = ?, importance = ?
                    WHERE id = ?
                    """,
                    (now, max(int(existing["importance"]), int(importance)), existing["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO remembered_facts (category, fact, source, importance, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (cleaned_category, cleaned_fact, source, int(importance), now, now),
                )
            conn.commit()
        logger.info("Remembered boss fact: category=%s", cleaned_category)

    def get_remembered_facts(
        self,
        *,
        category: str | None = None,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT category, fact, source, importance, updated_at
            FROM remembered_facts
        """
        params: tuple[Any, ...]
        if category:
            query += " WHERE category = ?"
            params = (category,)
        else:
            params = ()
        query += " ORDER BY importance DESC, updated_at DESC LIMIT ?"
        rows_limit = max(1, int(limit))
        with self._connection() as conn:
            rows = conn.execute(query, (*params, rows_limit)).fetchall()
        return [dict(row) for row in rows]

    def summarize_boss_profile(self, limit: int = 8) -> str | None:
        parts: list[str] = []
        preferred_name = self.get_preference("preferred_name")
        response_style = self.get_preference("response_style")
        if preferred_name:
            parts.append(f"name={preferred_name}")
        if response_style:
            parts.append(f"reply_style={response_style}")
        facts = self.get_remembered_facts(limit=limit)
        if facts:
            fact_text = "; ".join(
                f"{item['category']}: {item['fact']}" for item in facts
            )
            parts.append(f"remembered={fact_text}")
        if not parts:
            return None
        return "Boss profile: " + "; ".join(parts)

    def save_action_audit(
        self,
        *,
        intent_data: dict[str, Any],
        action_result: dict[str, Any],
        risk: str = "normal",
    ) -> None:
        timestamp = datetime.now(timezone.utc).isoformat()
        intent = str(intent_data.get("intent", "unknown"))
        status = "error" if action_result.get("error") else "ok"
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO action_audit (timestamp, intent, risk, status, parameters_json, result_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    intent,
                    risk,
                    status,
                    safe_json_dumps(dict(intent_data.get("parameters") or {})),
                    safe_json_dumps(action_result),
                ),
            )
            conn.commit()

    def get_recent_action_audit(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT timestamp, intent, risk, status, parameters_json, result_json
                FROM action_audit
                ORDER BY id DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def _prune_conversations(self) -> None:
        with self._connection() as conn:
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
