"""Regression tests for schedule-aware chat and safer schedule parsing."""

from datetime import date

from backend.app.schemas.intent_schema import IntentType, ParsedIntent, QueryIntentPayload, TaskIntentPayload
from backend.app.services.conversation_service import ConversationService
from backend.app.services.intent_parser_service import IntentParserService


def test_schedule_query_heuristic_wins_over_spurious_write_intent():
    """Schedule-looking messages should not be overridden by unrelated write intents."""
    service = IntentParserService()
    heuristic = ParsedIntent(
        intent=IntentType.QUERY_SCHEDULE,
        confidence=0.78,
        query=QueryIntentPayload(scope="today", target_date="2026-04-29"),
        reply="我来看看你的课表。",
    )
    llm_intent = ParsedIntent(
        intent=IntentType.CREATE_TASK,
        confidence=0.95,
        task=TaskIntentPayload(title="完全无关的作业", priority="high"),
        reply="先记成任务。",
    )

    chosen = service._prefer_safer_intent(heuristic, llm_intent)

    assert chosen.intent == IntentType.QUERY_SCHEDULE
    assert chosen.query is not None
    assert chosen.query.target_date == "2026-04-29"


def test_schedule_query_heuristic_recognizes_read_schedule_then_plan_phrase():
    """Mixed phrasing like 'read tomorrow's schedule then plan' should still register as a schedule query."""
    service = IntentParserService()

    heuristic = service._heuristic_parse("你先读取一下我明天的课表，然后再规划")

    assert heuristic.intent == IntentType.QUERY_SCHEDULE
    assert heuristic.query is not None
    assert heuristic.query.target_date is not None


def test_conversation_schedule_context_uses_requested_day():
    """Schedule-aware chat should pull the schedule for the referenced day, not only today."""
    service = ConversationService(provider=object())

    summary = service._build_schedule_context(date(2026, 4, 29), None)

    assert "2026-04-29 周三" in summary
    assert "概率论与数理统计" in summary
    assert "跨文化交际" in summary


def test_schedule_planning_request_uses_conversation_reply(monkeypatch):
    """Messages that ask to read the schedule and then plan should use the planning chat flow."""
    from backend.app.services import inbox_service

    class _StubParser:
        def parse(self, text: str) -> ParsedIntent:  # noqa: ARG002
            return ParsedIntent(
                intent=IntentType.QUERY_SCHEDULE,
                confidence=0.99,
                query=QueryIntentPayload(scope="today", target_date="2026-04-29"),
                reply="我来看看明天的课表。",
            )

    class _StubConversationService:
        def reply(self, text: str) -> str:  # noqa: ARG002
            return "先读完明天课表，再给你排计划。"

    monkeypatch.setattr(inbox_service, "_get_parser", lambda: _StubParser())
    monkeypatch.setattr(inbox_service, "_get_conversation_service", lambda: _StubConversationService())

    result = inbox_service.handle_inbound(
        source="web",
        sender_id="schedule_user",
        message_type="text",
        raw_payload="{}",
        raw_text="你先读取一下我明天的课表，然后再规划",
    )

    assert result["intent_type"] == IntentType.QUERY_SCHEDULE.value
    assert result["reply"] == "先读完明天课表，再给你排计划。"
