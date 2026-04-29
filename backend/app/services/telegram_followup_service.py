"""Autonomous Telegram follow-up prompts after scheduled blocks end."""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timedelta
from typing import Optional

from sqlmodel import Session, select

from backend.app.config import settings
from backend.app.database import get_engine
from backend.app.models.auto_reflection import AutoReflection
from backend.app.models.calendar_event import CalendarEvent
from backend.app.models.inbox_event import InboxEvent
from backend.app.models.task import Task

logger = logging.getLogger(__name__)

_worker_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()

_LOOKBACK_HOURS = 24
_MIN_GAP_MINUTES = 45
_MAX_PROMPTS_PER_DAY = 3
_RESPONSE_WINDOW_HOURS = 6
_SKIPPED_EVENT_TYPES = {"meal", "commute"}


def start_followup_worker() -> None:
    """Start the autonomous Telegram follow-up worker."""
    global _worker_thread

    if not settings.telegram_followup_enabled:
        logger.info("Telegram follow-up worker disabled by settings")
        return

    if _worker_thread and _worker_thread.is_alive():
        logger.info("Telegram follow-up worker already running")
        return

    _stop_event.clear()
    _worker_thread = threading.Thread(
        target=_run_worker,
        daemon=True,
        name="telegram-followup-worker",
    )
    _worker_thread.start()
    logger.info("Telegram follow-up worker started")


def stop_followup_worker() -> None:
    """Stop the autonomous Telegram follow-up worker."""
    global _worker_thread

    _stop_event.set()
    if _worker_thread and _worker_thread.is_alive():
        _worker_thread.join(timeout=2)
    _worker_thread = None


def scan_due_followups(now: datetime | None = None) -> int:
    """Send at most one due follow-up prompt."""
    if not settings.telegram_followup_enabled:
        return 0

    user_id = _resolve_primary_telegram_user_id()
    if not user_id:
        return 0

    current_time = now or datetime.now()
    if not _can_send_prompt(user_id, current_time):
        return 0

    due_items = _collect_due_items(current_time)
    if not due_items:
        return 0

    item = due_items[0]
    prompt_text = _build_followup_prompt(item["title"], item["start_at"], item["end_at"])
    try:
        from backend.app.services.telegram_service import send_proactive_message
    except ModuleNotFoundError:
        logger.warning("Telegram dependencies missing; skipping proactive follow-up send")
        return 0

    if not send_proactive_message(user_id, prompt_text):
        return 0

    reflection = AutoReflection(
        id=f"reflect_{uuid.uuid4().hex[:10]}",
        source_type=item["source_type"],
        source_id=item["source_id"],
        source_title=item["title"],
        telegram_user_id=user_id,
        scheduled_for=item["end_at"],
        prompt_text=prompt_text,
        sent_at=current_time.isoformat(),
    )
    with Session(get_engine()) as session:
        session.add(reflection)
        session.commit()

    logger.info(
        "Sent Telegram follow-up for %s %s ending at %s",
        item["source_type"],
        item["source_id"],
        item["end_at"],
    )
    return 1


def capture_followup_response(sender_id: str, text: str, received_at: datetime | None = None) -> str | None:
    """Attach the next Telegram reply to the most recent pending follow-up."""
    if not sender_id or not text.strip() or text.startswith("/"):
        return None

    current_time = received_at or datetime.now()
    cutoff = current_time - timedelta(hours=_RESPONSE_WINDOW_HOURS)

    with Session(get_engine()) as session:
        statement = (
            select(AutoReflection)
            .where(AutoReflection.telegram_user_id == sender_id)
            .where(AutoReflection.sent_at.is_not(None))
            .where(AutoReflection.answered_at.is_(None))
            .order_by(AutoReflection.sent_at.desc())  # type: ignore[arg-type]
        )
        pending = session.exec(statement).first()
        if pending is None or pending.sent_at is None:
            return None

        sent_at = _parse_iso_datetime(pending.sent_at)
        if sent_at is None or sent_at < cutoff:
            return None

        pending.answered_at = current_time.isoformat()
        pending.response_text = text.strip()
        session.add(pending)
        session.commit()
        return f"我先记下你对「{pending.source_title}」的反馈了。"


def list_recent_answered_reflections(limit: int = 3) -> list[AutoReflection]:
    """Return the newest answered follow-up reflections."""
    with Session(get_engine()) as session:
        statement = (
            select(AutoReflection)
            .where(AutoReflection.answered_at.is_not(None))
            .order_by(AutoReflection.answered_at.desc())  # type: ignore[arg-type]
            .limit(limit)
        )
        return list(session.exec(statement).all())


def _run_worker() -> None:
    poll_seconds = max(settings.telegram_followup_poll_seconds, 15)
    while not _stop_event.is_set():
        try:
            scan_due_followups()
        except Exception as exc:  # pragma: no cover - defensive logging
            logger.warning("Telegram follow-up scan failed: %s", exc, exc_info=True)
        _stop_event.wait(poll_seconds)


def _resolve_primary_telegram_user_id() -> str | None:
    with Session(get_engine()) as session:
        statement = (
            select(InboxEvent)
            .where(InboxEvent.source == "telegram")
            .where(InboxEvent.sender_id != "")
            .order_by(InboxEvent.created_at.desc())  # type: ignore[arg-type]
            .limit(1)
        )
        latest = session.exec(statement).first()
    return latest.sender_id if latest else None


def _can_send_prompt(user_id: str, current_time: datetime) -> bool:
    day_prefix = current_time.strftime("%Y-%m-%d")
    day_sent = 0
    latest_sent: datetime | None = None

    with Session(get_engine()) as session:
        statement = (
            select(AutoReflection)
            .where(AutoReflection.telegram_user_id == user_id)
            .where(AutoReflection.sent_at.is_not(None))
            .order_by(AutoReflection.sent_at.desc())  # type: ignore[arg-type]
        )
        reflections = list(session.exec(statement).all())

    for item in reflections:
        if item.sent_at is None:
            continue
        if item.sent_at.startswith(day_prefix):
            day_sent += 1
        if latest_sent is None:
            latest_sent = _parse_iso_datetime(item.sent_at)

    if day_sent >= _MAX_PROMPTS_PER_DAY:
        return False

    if latest_sent is None:
        return True

    return current_time - latest_sent >= timedelta(minutes=_MIN_GAP_MINUTES)


def _collect_due_items(current_time: datetime) -> list[dict]:
    cutoff = current_time - timedelta(minutes=max(settings.telegram_followup_delay_minutes, 0))
    earliest = cutoff - timedelta(hours=_LOOKBACK_HOURS)
    items: list[dict] = []

    with Session(get_engine()) as session:
        for task in session.exec(select(Task)).all():
            if not task.start_at or not task.due_at:
                continue
            if task.project == "calendar":
                continue
            if task.status in {"cancelled", "deferred"}:
                continue
            due_dt = _parse_iso_datetime(task.due_at)
            start_dt = _parse_iso_datetime(task.start_at)
            if due_dt is None or start_dt is None:
                continue
            if not (earliest <= due_dt <= cutoff):
                continue
            if _reflection_exists("task", task.id, task.due_at):
                continue
            items.append(
                {
                    "source_type": "task",
                    "source_id": task.id,
                    "title": task.title,
                    "start_at": task.start_at,
                    "end_at": task.due_at,
                    "sort_at": due_dt,
                }
            )

        for event in session.exec(select(CalendarEvent)).all():
            if event.event_type in _SKIPPED_EVENT_TYPES:
                continue
            end_dt = _parse_iso_datetime(event.end_at)
            start_dt = _parse_iso_datetime(event.start_at)
            if end_dt is None or start_dt is None:
                continue
            if not (earliest <= end_dt <= cutoff):
                continue
            if _reflection_exists("calendar_event", event.id, event.end_at):
                continue
            items.append(
                {
                    "source_type": "calendar_event",
                    "source_id": event.id,
                    "title": event.title,
                    "start_at": event.start_at,
                    "end_at": event.end_at,
                    "sort_at": end_dt,
                }
            )

    items.sort(key=lambda item: item["sort_at"])
    return items


def _reflection_exists(source_type: str, source_id: str, scheduled_for: str) -> bool:
    with Session(get_engine()) as session:
        statement = select(AutoReflection).where(
            AutoReflection.source_type == source_type,
            AutoReflection.source_id == source_id,
            AutoReflection.scheduled_for == scheduled_for,
        )
        return session.exec(statement).first() is not None


def _build_followup_prompt(title: str, start_at: str, end_at: str) -> str:
    start_label = _format_clock(start_at)
    end_label = _format_clock(end_at)
    return (
        f"你刚结束了「{title}」({start_label}-{end_label})。\n"
        "我想收一下这段时间的真实体验：\n"
        "1. 完成得怎么样？\n"
        "2. 你现在的感觉/状态如何？\n"
        "3. 有没有卡点，或者下次要调整的地方？\n"
        "你直接回一句自然语言就行，我会记到后面的安排里。"
    )


def _format_clock(value: str) -> str:
    parsed = _parse_iso_datetime(value)
    if parsed is None:
        return value[11:16] if len(value) >= 16 else value
    return parsed.strftime("%H:%M")


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
