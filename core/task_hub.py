from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from threading import Lock
from typing import Any
from uuid import uuid4


@dataclass(frozen=True)
class ActivityRecord:
    id: str
    title: str
    intent: str
    kind: str
    risk: str
    status: str
    detail: str
    started_at: str
    updated_at: str


@dataclass(frozen=True)
class FeedRecord:
    id: str
    role: str
    text: str
    timestamp: str


class TaskHub:
    def __init__(self, *, max_records: int = 80) -> None:
        self.max_records = max(10, int(max_records))
        self._lock = Lock()
        self._records: list[ActivityRecord] = []
        self._feed: list[FeedRecord] = []
        self._focus_title = "Standing by"
        self._focus_detail = "Waiting for the boss."
        self._last_user_text = ""
        self._last_assistant_text = ""
        self._system_state = "online"
        self._state_detail = "FRIDAY is listening."
        self._next_steps: list[str] = [
            "Listen for the boss",
            "Classify intent",
            "Validate safety",
            "Execute and verify",
        ]
        self._started_at = datetime.now(timezone.utc)

    def set_system_state(self, state: str, detail: str | None = None) -> None:
        with self._lock:
            self._system_state = state
            if detail:
                self._state_detail = detail

    def set_next_steps(self, steps: list[str]) -> None:
        cleaned = [step.strip() for step in steps if step.strip()]
        with self._lock:
            self._next_steps = cleaned[:8] or self._next_steps

    def start_activity(
        self,
        *,
        title: str,
        intent: str = "unknown",
        kind: str = "task",
        risk: str = "normal",
        detail: str = "Running",
    ) -> str:
        now = datetime.now(timezone.utc).isoformat()
        record = ActivityRecord(
            id=uuid4().hex[:10],
            title=title.strip()[:120] or intent,
            intent=intent,
            kind=kind,
            risk=risk,
            status="running",
            detail=detail,
            started_at=now,
            updated_at=now,
        )
        with self._lock:
            self._records.insert(0, record)
            self._focus_title = record.title
            self._focus_detail = record.detail
            del self._records[self.max_records :]
        return record.id

    def finish_activity(
        self,
        activity_id: str | None,
        *,
        status: str,
        detail: str = "",
    ) -> None:
        if not activity_id:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            updated: list[ActivityRecord] = []
            for record in self._records:
                if record.id == activity_id:
                    updated_detail = detail[:240] if detail else status
                    updated.append(
                        ActivityRecord(
                            **{
                                **asdict(record),
                                "status": status,
                                "detail": updated_detail,
                                "updated_at": now,
                            }
                        )
                    )
                    self._focus_title = record.title
                    self._focus_detail = updated_detail
                else:
                    updated.append(record)
            self._records = updated

    def note_feed(self, *, role: str, text: str) -> str:
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            return ""
        now = datetime.now(timezone.utc).isoformat()
        record = FeedRecord(
            id=uuid4().hex[:10],
            role=role,
            text=cleaned[:600],
            timestamp=now,
        )
        with self._lock:
            self._feed.insert(0, record)
            del self._feed[self.max_records :]
            if role == "boss":
                self._last_user_text = cleaned
            elif role == "friday":
                self._last_assistant_text = cleaned
            elif role in {"action", "file", "app", "system"}:
                self._focus_title = role.title()
                self._focus_detail = cleaned
        return record.id

    def note_event(
        self,
        *,
        title: str,
        status: str = "ok",
        detail: str = "",
        intent: str = "system",
        kind: str = "event",
        risk: str = "normal",
    ) -> str:
        activity_id = self.start_activity(
            title=title,
            intent=intent,
            kind=kind,
            risk=risk,
            detail=detail or status,
        )
        self.finish_activity(activity_id, status=status, detail=detail or status)
        return activity_id

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            records = [asdict(record) for record in self._records]
            feed = [asdict(record) for record in self._feed]
            active = sum(1 for record in self._records if record.status == "running")
            completed = sum(1 for record in self._records if record.status == "ok")
            failed = sum(1 for record in self._records if record.status == "error")
            state = self._system_state
            detail = self._state_detail
            next_steps = list(self._next_steps)
            focus_title = self._focus_title
            focus_detail = self._focus_detail
            last_user_text = self._last_user_text
            last_assistant_text = self._last_assistant_text
        uptime_seconds = int((datetime.now(timezone.utc) - self._started_at).total_seconds())
        return {
            "system_state": state,
            "state_detail": detail,
            "active_count": active,
            "completed_count": completed,
            "failed_count": failed,
            "total_count": len(records),
            "uptime_seconds": uptime_seconds,
            "next_steps": next_steps,
            "focus_title": focus_title,
            "focus_detail": focus_detail,
            "last_user_text": last_user_text,
            "last_assistant_text": last_assistant_text,
            "records": records,
            "feed": feed,
        }
