"""Regression tests for inbox routing, local fallback, and daily state signals."""

from datetime import datetime

from sqlmodel import Session, select

from backend.app.config import settings
from backend.app.database import get_engine
from backend.app.models.calendar_event import CalendarEvent
from backend.app.models.daily_state_signal import DailyStateSignal
from backend.app.models.inbox_event import InboxEvent
from backend.app.models.task import Task
from backend.app.schemas.intent_schema import (
    CompleteTaskPayload,
    EventIntentPayload,
    IntentType,
    MoodIntentPayload,
    ParsedIntent,
    QueryIntentPayload,
    TaskIntentPayload,
)
from backend.app.schemas.task_schema import TaskCreate
from backend.app.services import inbox_service
from backend.app.services.daily_state_service import DailyStateService
from backend.app.services.task_service import TaskService


class _StubParser:
    """Simple parser stub used to make inbox tests deterministic."""

    def __init__(self, intent: ParsedIntent):
        self._intent = intent

    def parse(self, text: str) -> ParsedIntent:  # noqa: ARG002
        return self._intent


class _StubConversationService:
    """Simple chat fallback stub used to make conversation tests deterministic."""

    def __init__(self, reply: str):
        self._reply = reply

    def reply(self, text: str) -> str:  # noqa: ARG002
        return self._reply


class _FailingConnector:
    """Stub Dida connector that simulates sync failures."""

    class _Client:
        def close(self):
            return None

    def __init__(self):
        self.client = self._Client()

    def create_task_from_intent(self, **kwargs):  # noqa: ARG002
        from backend.app.connectors.base_task_connector import ExternalActionResult

        return ExternalActionResult(success=False, error="simulated dida failure")


class _CapturingConnector:
    """Stub Dida connector that records the outgoing payload."""

    class _Client:
        def close(self):
            return None

    def __init__(self):
        self.client = self._Client()
        self.calls = []

    def create_task_from_intent(self, **kwargs):
        from backend.app.connectors.base_task_connector import ExternalActionResult

        self.calls.append(kwargs)
        return ExternalActionResult(success=True, external_id="captured_task")


def test_local_fallback_create_task_persists_record(monkeypatch):
    """Create-task intents must really write a local task when Dida is unavailable."""
    monkeypatch.setattr(settings, "dida_access_token", "")
    title = "local fallback task"
    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.CREATE_TASK,
                confidence=0.99,
                task=TaskIntentPayload(title=title, priority="high"),
                reply="Task saved.",
            )
        ),
    )

    result = inbox_service.handle_inbound(
        source="telegram",
        sender_id="user_a",
        message_type="text",
        raw_payload="<xml />",
        raw_text=title,
    )
    reply = result["reply"]

    assert "local" in reply.lower()

    with Session(get_engine()) as session:
        statement = select(Task).where(Task.title == title)
        task = session.exec(statement).first()
        assert task is not None
        assert task.source == "telegram"
        assert task.status == "todo"
        session.delete(task)
        session.commit()


def test_local_fallback_complete_task_updates_status(monkeypatch):
    """Complete-task fallback must really mark a local task done."""
    task = TaskService().create(
        TaskCreate(
            title="local completion task",
            importance=3,
            urgency=3,
            source="manual",
        )
    )
    monkeypatch.setattr(settings, "dida_access_token", "")
    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.COMPLETE_TASK,
                confidence=0.99,
                complete=CompleteTaskPayload(task_keyword="completion"),
                reply="Task completed.",
            )
        ),
    )

    result = inbox_service.handle_inbound(
        source="telegram",
        sender_id="user_b",
        message_type="text",
        raw_payload="<xml />",
        raw_text="mark local completion task done",
    )
    reply = result["reply"]

    assert "local" in reply.lower()
    refreshed = TaskService().get(task.id)
    assert refreshed is not None
    assert refreshed.status == "done"

    with Session(get_engine()) as session:
        task_row = session.get(Task, task.id)
        if task_row is not None:
            session.delete(task_row)
            session.commit()


def test_query_today_tasks_returns_real_local_tasks(monkeypatch):
    """Today-query replies should summarize actual local tasks, not placeholders."""
    due_at = datetime.now().replace(hour=18, minute=0, second=0, microsecond=0).isoformat()
    title = "today query task"
    TaskService().create(
        TaskCreate(
            title=title,
            importance=4,
            urgency=4,
            due_at=due_at,
            source="manual",
        )
    )
    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.QUERY_TODAY_TASKS,
                confidence=0.99,
                query=QueryIntentPayload(scope="today"),
                reply="Checking tasks.",
            )
        ),
    )

    result = inbox_service.handle_inbound(
        source="telegram",
        sender_id="user_c",
        message_type="text",
        raw_payload="<xml />",
        raw_text="what are my tasks today",
    )
    reply = result["reply"]

    assert title in reply

    with Session(get_engine()) as session:
        statement = select(Task).where(Task.title == title)
        task = session.exec(statement).first()
        if task is not None:
            session.delete(task)
            session.commit()


def test_log_mood_records_signal_and_changes_planning_overrides(monkeypatch):
    """Mood logs should persist a state signal and tighten planning constraints."""
    today = datetime.now().strftime("%Y-%m-%d")
    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.LOG_MOOD,
                confidence=0.99,
                mood=MoodIntentPayload(mood_label="tired", energy_level=1, stress_level=5),
                reply="Received. Taking today lighter.",
            )
        ),
    )

    result = inbox_service.handle_inbound(
        source="telegram",
        sender_id="user_d",
        message_type="text",
        raw_payload="<xml />",
        raw_text="I feel exhausted today",
    )
    reply = result["reply"]

    assert "已记录" in reply

    with Session(get_engine()) as session:
        statement = select(DailyStateSignal).where(DailyStateSignal.date == today)
        signals = session.exec(statement).all()
        assert len(signals) > 0

    overrides = DailyStateService().get_planning_overrides(
        today,
        {"planning_capacity_ratio": 0.75, "max_deep_work_blocks": 3},
    )
    assert overrides["planning_capacity_ratio"] <= 0.35
    assert overrides["max_deep_work_blocks"] == 0

    with Session(get_engine()) as session:
        statement = select(DailyStateSignal).where(DailyStateSignal.date == today)
        for signal in session.exec(statement).all():
            session.delete(signal)
        session.commit()


def test_unknown_intent_uses_personalized_chat_fallback(monkeypatch):
    """Unknown or chat-like messages should go through the personalized fallback."""
    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.UNKNOWN,
                confidence=0.2,
                reply="我先按聊天理解。",
            )
        ),
    )
    monkeypatch.setattr(
        inbox_service,
        "_get_conversation_service",
        lambda: _StubConversationService("下午先做最急的事，低能量时段留轻任务。"),
    )

    result = inbox_service.handle_inbound(
        source="web",
        sender_id="user_e",
        message_type="text",
        raw_payload="对于今天下午的日程你有什么建议",
        raw_text="对于今天下午的日程你有什么建议",
    )

    assert result["reply"] == "下午先做最急的事，低能量时段留轻任务。"


def test_create_calendar_event_intent_creates_event_and_local_reminder(monkeypatch):
    """Calendar-event intents should create a real event plus a reminder task."""
    monkeypatch.setattr(settings, "dida_access_token", "")
    title = "跟朋友吃饭"
    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.CREATE_CALENDAR_EVENT,
                confidence=0.95,
                event=EventIntentPayload(
                    title=title,
                    start_at="2026-04-27T18:00:00",
                    end_at="2026-04-27T20:00:00",
                    location="食堂",
                ),
                reply="已经帮你记下这个安排。",
            )
        ),
    )

    result = inbox_service.handle_inbound(
        source="web",
        sender_id="user_f",
        message_type="text",
        raw_payload=title,
        raw_text=title,
    )

    assert "已创建日程" in result["reply"]

    with Session(get_engine()) as session:
        event_stmt = select(CalendarEvent).where(CalendarEvent.title == title)
        task_stmt = select(Task).where(Task.title == title)
        created_event = session.exec(event_stmt).first()
        created_task = session.exec(task_stmt).first()

        assert created_event is not None
        assert created_event.location == "食堂"
        assert created_task is not None
        assert created_task.project == "calendar"

        session.delete(created_event)
        session.delete(created_task)
        session.commit()


def test_create_calendar_event_syncs_timed_block_to_dida(monkeypatch):
    """Calendar events synced to Dida should use start/end blocks and recurrence metadata."""
    monkeypatch.setattr(settings, "dida_access_token", "fake-token")
    capturing_connector = _CapturingConnector()
    monkeypatch.setattr(inbox_service, "_get_dida_connector", lambda: capturing_connector)
    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.CREATE_CALENDAR_EVENT,
                confidence=0.95,
                event=EventIntentPayload(
                    title="复习概率论",
                    start_at="2026-04-28T15:30:00",
                    end_at="2026-04-28T17:30:00",
                    time_zone="Asia/Shanghai",
                    repeat_flag="RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE,FR",
                ),
                reply="先记上。",
            )
        ),
    )

    result = inbox_service.handle_inbound(
        source="web",
        sender_id="user_timed_block",
        message_type="text",
        raw_payload="每周一三五下午三点半到五点半复习概率论",
        raw_text="每周一三五下午三点半到五点半复习概率论",
    )

    assert "已创建日程" in result["reply"]
    assert "滴答" in result["reply"]
    assert len(capturing_connector.calls) == 1
    payload = capturing_connector.calls[0]
    assert payload["start_at"] == "2026-04-28T15:30:00"
    assert payload["due_at"] == "2026-04-28T17:30:00"
    assert payload["time_zone"] == "Asia/Shanghai"
    assert payload["repeat_flag"] == "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE,FR"
    assert payload["reminders"] == ["TRIGGER:PT0S"]
    assert payload["movable"] is False


def test_query_schedule_uses_requested_date(monkeypatch):
    """Schedule queries should respect target_date instead of always using today."""
    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.QUERY_SCHEDULE,
                confidence=0.95,
                query=QueryIntentPayload(scope="today", target_date="2026-04-28"),
                reply="我来看看明天的课表。",
            )
        ),
    )

    result = inbox_service.handle_inbound(
        source="web",
        sender_id="user_g",
        message_type="text",
        raw_payload="明天课表",
        raw_text="明天课表",
    )

    assert "2026-04-28" in result["reply"]
    assert "离散数学" in result["reply"] or "马克思" in result["reply"]


def test_create_task_falls_back_local_when_dida_sync_fails(monkeypatch):
    """If Dida write fails, the task should still be created in LifeOps."""
    title = "fallback after dida error"
    monkeypatch.setattr(settings, "dida_access_token", "fake-token")
    monkeypatch.setattr(inbox_service, "_get_dida_connector", lambda: _FailingConnector())
    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.CREATE_TASK,
                confidence=0.99,
                task=TaskIntentPayload(title=title, priority="high"),
                reply="create it",
            )
        ),
    )

    result = inbox_service.handle_inbound(
        source="web",
        sender_id="user_h",
        message_type="text",
        raw_payload=title,
        raw_text=title,
    )

    assert "LifeOps" in result["reply"]
    assert "滴答失败" in result["reply"]

    with Session(get_engine()) as session:
        task = session.exec(select(Task).where(Task.title == title)).first()
        assert task is not None
        session.delete(task)
        session.commit()


def test_sync_recent_plan_request_creates_tasks_from_last_reply(monkeypatch):
    """A follow-up 'sync those tasks' request should materialize the recent plan."""
    monkeypatch.setattr(settings, "dida_access_token", "")

    with Session(get_engine()) as session:
        session.add(
            InboxEvent(
                id="history_plan_sync_case",
                source="web",
                sender_id="web_user",
                message_type="text",
                raw_payload="plan",
                raw_text="帮我安排一下",
                reply_text=(
                    "**15:30-16:30** | ✅ 复习并整理离散数学笔记\n"
                    "**16:30-17:30** | ✅ 英语词汇专项\n"
                    "**17:30-18:15** | ✅ 晚饭和放松\n"
                    "**18:15-19:25** | ✅ 轻量复习"
                ),
                status="executed",
            )
        )
        session.commit()

    monkeypatch.setattr(
        inbox_service,
        "_get_parser",
        lambda: _StubParser(
            ParsedIntent(
                intent=IntentType.UPDATE_TASK,
                confidence=0.99,
                reply="sync recent plan",
            )
        ),
    )

    result = inbox_service.handle_inbound(
        source="web",
        sender_id="web_user",
        message_type="text",
        raw_payload="把轻量复习那个部分改成整理概率论吧，然后把这几个日程同步到滴答清单",
        raw_text="把轻量复习那个部分改成整理概率论吧，然后把这几个日程同步到滴答清单",
    )

    assert "已写入 4 个任务" in result["reply"]
    assert "整理概率论" in result["reply"]

    today_prefix = datetime.now().strftime("%Y-%m-%d")
    with Session(get_engine()) as session:
        tasks = session.exec(select(Task).where(Task.project == "chat_plan")).all()
        titles = [task.title for task in tasks]
        due_dates = [task.due_at for task in tasks]
        assert "整理概率论" in titles
        assert len(tasks) >= 4
        assert any(due_at and due_at.startswith(today_prefix) for due_at in due_dates)

        for task in tasks:
            session.delete(task)
        history = session.get(InboxEvent, "history_plan_sync_case")
        if history is not None:
            session.delete(history)
        session.commit()


def test_batch_intent_routes_all_sub_intents():
    """A BATCH intent with multiple sub-intents should execute each one."""
    batch_intent = ParsedIntent(
        intent=IntentType.BATCH,
        confidence=0.93,
        reply="\u6536\u5230\uff0c2 \u4e2a\u64cd\u4f5c\u5df2\u5904\u7406\u3002",
        sub_intents=[
            ParsedIntent(
                intent=IntentType.CREATE_CALENDAR_EVENT,
                confidence=0.94,
                event=EventIntentPayload(
                    title="\u4e0a\u5bb6\u6559",
                    start_at="2026-05-01T14:00:00",
                    end_at="2026-05-01T16:00:00",
                ),
                reply="\u5bb6\u6559\u5148\u8bb0\u4e0a\u3002",
            ),
            ParsedIntent(
                intent=IntentType.CREATE_TASK,
                confidence=0.88,
                task=TaskIntentPayload(title="\u590d\u4e60\u6982\u7387\u8bba", priority="medium"),
                reply="\u590d\u4e60\u4efb\u52a1\u4e5f\u8bb0\u4e0a\u3002",
            ),
        ],
    )

    old_parser = inbox_service._parser
    old_conv = inbox_service._conversation_service
    inbox_service._parser = _StubParser(batch_intent)
    inbox_service._conversation_service = _StubConversationService("fallback")

    try:
        result = inbox_service.handle_inbound(
            source="web",
            sender_id="test_batch",
            message_type="text",
            raw_payload="batch test",
            raw_text="batch test",
        )

        reply = result["reply"]
        # Top-level summary present
        assert "2" in reply
        # Both sub-intents should produce numbered replies
        assert "1." in reply
        assert "2." in reply
        # The calendar event should have been created
        assert "\u4e0a\u5bb6\u6559" in reply or "\u65e5\u7a0b" in reply
        # The task should have been created
        assert "\u590d\u4e60\u6982\u7387\u8bba" in reply or "\u4efb\u52a1" in reply

        # Verify both items exist in DB
        with Session(get_engine()) as session:
            cal_events = session.exec(
                select(CalendarEvent).where(CalendarEvent.title == "\u4e0a\u5bb6\u6559")
            ).all()
            assert len(cal_events) >= 1

            tasks = session.exec(
                select(Task).where(Task.title == "\u590d\u4e60\u6982\u7387\u8bba")
            ).all()
            assert len(tasks) >= 1

            # Cleanup
            for item in cal_events:
                session.delete(item)
            for item in tasks:
                session.delete(item)
            # Clean inbox events
            for ev in session.exec(
                select(InboxEvent).where(InboxEvent.sender_id == "test_batch")
            ).all():
                session.delete(ev)
            session.commit()
    finally:
        inbox_service._parser = old_parser
        inbox_service._conversation_service = old_conv
