"""Tests for autonomous Telegram follow-up prompts."""

from datetime import datetime, timedelta
from unittest.mock import patch

from sqlmodel import Session, select

from backend.app.database import get_engine
from backend.app.models.auto_reflection import AutoReflection
from backend.app.models.inbox_event import InboxEvent
from backend.app.models.task import Task
from backend.app.services.telegram_followup_service import (
    capture_followup_response,
    scan_due_followups,
)


def test_scan_due_followups_sends_due_task_prompt_and_records_reflection():
    now = datetime(2026, 5, 2, 18, 0, 0)

    with Session(get_engine()) as session:
        session.add(
            InboxEvent(
                id="inbox_tg_seed",
                source="telegram",
                sender_id="12345",
                message_type="text",
                raw_payload="hi",
                raw_text="hi",
                status="executed",
                created_at=now.isoformat(),
            )
        )
        session.add(
            Task(
                id="task_due_followup",
                source="manual",
                title="整理概率论笔记",
                project="chat_plan",
                status="todo",
                importance=4,
                urgency=3,
                start_at=(now - timedelta(hours=2)).isoformat(),
                due_at=(now - timedelta(minutes=10)).isoformat(),
                time_zone="Asia/Shanghai",
                repeat_flag=None,
                estimated_minutes=110,
                energy_type="normal",
                difficulty=3,
                movable=False,
            )
        )
        session.commit()

    with patch(
        "backend.app.services.telegram_followup_service.settings.telegram_followup_enabled",
        True,
    ), patch(
        "backend.app.services.telegram_followup_service.settings.telegram_followup_delay_minutes",
        5,
    ), patch(
        "backend.app.services.telegram_service.send_proactive_message",
        return_value=True,
    ) as mock_send:
        sent_count = scan_due_followups(now=now)

    assert sent_count == 1
    mock_send.assert_called_once()
    with Session(get_engine()) as session:
        reflection = session.exec(
            select(AutoReflection).where(AutoReflection.source_id == "task_due_followup")
        ).first()
        assert reflection is not None
        assert reflection.source_type == "task"
        assert reflection.telegram_user_id == "12345"
        assert "整理概率论笔记" in reflection.prompt_text


def test_capture_followup_response_marks_answered():
    sent_at = datetime(2026, 4, 28, 19, 0, 0)

    with Session(get_engine()) as session:
        session.add(
            AutoReflection(
                id="reflect_pending",
                source_type="task",
                source_id="task_x",
                source_title="复盘家教",
                telegram_user_id="54321",
                scheduled_for=sent_at.isoformat(),
                prompt_text="test",
                sent_at=sent_at.isoformat(),
            )
        )
        session.commit()

    ack = capture_followup_response(
        "54321",
        "今天有点累，但家教部分其实讲顺了。",
        received_at=sent_at + timedelta(minutes=8),
    )

    assert ack is not None
    assert "复盘家教" in ack
    with Session(get_engine()) as session:
        reflection = session.get(AutoReflection, "reflect_pending")
        assert reflection is not None
        assert reflection.answered_at is not None
        assert reflection.response_text == "今天有点累，但家教部分其实讲顺了。"
