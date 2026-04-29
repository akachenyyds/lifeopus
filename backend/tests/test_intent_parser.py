"""Regression tests for timed-block and recurrence intent parsing."""

from datetime import date

from backend.app.services.intent_parser_service import IntentParserService


def test_extract_event_payload_for_recurring_timed_block():
    """Recurring timed study blocks should be parsed as calendar events with RRULE."""
    service = IntentParserService()

    event = service._extract_event_payload("每周一三五下午3:30到5:30复习概率论")

    assert event is not None
    assert event.title == "复习概率论"
    assert event.start_at is not None and event.start_at.endswith("15:30:00")
    assert event.end_at is not None and event.end_at.endswith("17:30:00")
    assert event.time_zone == "Asia/Shanghai"
    assert event.repeat_flag == "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE,FR"


def test_extract_event_payload_for_plain_timed_work_block():
    """Explicit time ranges should become timed blocks even without classic event keywords."""
    service = IntentParserService()

    event = service._extract_event_payload("今天15:30到17:30整理概率论笔记")

    assert event is not None
    assert event.title == "整理概率论笔记"
    assert event.start_at == f"{date.today().isoformat()}T15:30:00"
    assert event.end_at == f"{date.today().isoformat()}T17:30:00"
    assert event.repeat_flag is None
