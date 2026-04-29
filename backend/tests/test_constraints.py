"""Tests that the planning engine ACTUALLY respects user time constraints.

This is the "core credibility" test suite. If any of these fail,
the system cannot be trusted for daily use.

Run with:
    python -m pytest backend/tests/test_constraints.py -v
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlmodel import SQLModel, create_engine

# Setup test DB
_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
from backend.app.database import set_engine
set_engine(_engine)

from backend.app.models.task import Task  # noqa: F401
from backend.app.models.calendar_event import CalendarEvent  # noqa: F401
from backend.app.models.daily_plan import DailyPlan, PlanBlock  # noqa: F401
from backend.app.models.review import DailyReview  # noqa: F401
from backend.app.models.preference import UserPreference, PlanningRule, AuditLog  # noqa: F401

SQLModel.metadata.create_all(_engine)

from backend.app.connectors.mock_task_connector import MockTaskConnector
from backend.app.connectors.mock_calendar_connector import MockCalendarConnector
from backend.app.llm.mock_provider import MockLLMProvider
from backend.app.services.planning_service import PlanningService
from backend.app.utils.time_utils import time_to_minutes


def _make_service():
    return PlanningService(
        task_connector=MockTaskConnector(),
        calendar_connector=MockCalendarConnector(),
        llm_provider=MockLLMProvider(),
    )


def test_narrow_window_respected():
    """With wake=20:00 sleep=22:00, NO time block should fall outside 20:00-22:00.

    This is the exact reproduction of the P1 bug report:
    'I set wake_time=20:00, sleep_time=22:00 and still got 10:00-11:30 blocks.'
    """
    svc = _make_service()
    plan = svc.generate_daily_plan(
        date="2026-05-01",
        user_preferences={
            "wake_time": "20:00",
            "sleep_time": "22:00",
            "max_deep_work_blocks": 0,
            "buffer_minutes": 999,
        },
    )

    output = plan.model_dump()
    time_blocks = output["time_blocks"]

    # With only 2 hours and buffer=999, effectively NO task blocks should be placed
    task_blocks = [b for b in time_blocks if b.get("block_type") not in ("fixed_event",)]

    for block in task_blocks:
        start_m = time_to_minutes(block["start"])
        end_m = time_to_minutes(block["end"])
        # Must be within 20:00 (1200) to 22:00 (1320)
        assert start_m >= 1200, (
            f"Block '{block['title']}' starts at {block['start']} which is before wake_time 20:00"
        )
        assert end_m <= 1320, (
            f"Block '{block['title']}' ends at {block['end']} which is after sleep_time 22:00"
        )


def test_zero_deep_work_blocks():
    """With max_deep_work_blocks=0, no deep_work blocks should appear."""
    svc = _make_service()
    plan = svc.generate_daily_plan(
        date="2026-05-01",
        user_preferences={
            "wake_time": "08:00",
            "sleep_time": "23:00",
            "max_deep_work_blocks": 0,
            "buffer_minutes": 15,
        },
    )

    output = plan.model_dump()
    time_blocks = output["time_blocks"]

    deep_blocks = [b for b in time_blocks if b.get("block_type") == "deep_work"]
    assert len(deep_blocks) == 0, (
        f"Expected 0 deep_work blocks with max_deep_work_blocks=0, "
        f"got {len(deep_blocks)}: {[b['title'] for b in deep_blocks]}"
    )


def test_deep_work_limit_respected():
    """With max_deep_work_blocks=1, at most 1 deep_work block should appear."""
    svc = _make_service()
    plan = svc.generate_daily_plan(
        date="2026-05-01",
        user_preferences={
            "wake_time": "08:00",
            "sleep_time": "23:00",
            "max_deep_work_blocks": 1,
            "buffer_minutes": 15,
        },
    )

    output = plan.model_dump()
    time_blocks = output["time_blocks"]

    deep_blocks = [b for b in time_blocks if b.get("block_type") == "deep_work"]
    assert len(deep_blocks) <= 1, (
        f"Expected at most 1 deep_work block, got {len(deep_blocks)}: "
        f"{[b['title'] for b in deep_blocks]}"
    )


def test_time_blocks_within_free_slots():
    """All task blocks must fall within the computed free_slots."""
    svc = _make_service()
    plan = svc.generate_daily_plan(
        date="2026-05-01",
        user_preferences={
            "wake_time": "14:00",
            "sleep_time": "18:00",
            "max_deep_work_blocks": 3,
            "buffer_minutes": 10,
        },
    )

    output = plan.model_dump()
    time_blocks = output["time_blocks"]

    task_blocks = [b for b in time_blocks if b.get("block_type") != "fixed_event"]

    for block in task_blocks:
        start_m = time_to_minutes(block["start"])
        end_m = time_to_minutes(block["end"])
        # With wake=14:00 sleep=18:00, blocks must be within 840-1080
        assert start_m >= 840, (
            f"Block '{block['title']}' at {block['start']} is before wake_time 14:00"
        )
        assert end_m <= 1080, (
            f"Block '{block['title']}' at {block['end']} is after sleep_time 18:00"
        )


def test_buffer_minutes_applied():
    """With large buffer, fewer tasks should fit."""
    svc = _make_service()

    # Plan with 0 buffer
    plan_no_buffer = svc.generate_daily_plan(
        date="2026-05-01",
        user_preferences={
            "wake_time": "10:00",
            "sleep_time": "12:00",
            "max_deep_work_blocks": 3,
            "buffer_minutes": 0,
        },
    )

    # Plan with 60 buffer
    plan_big_buffer = svc.generate_daily_plan(
        date="2026-05-01",
        user_preferences={
            "wake_time": "10:00",
            "sleep_time": "12:00",
            "max_deep_work_blocks": 3,
            "buffer_minutes": 60,
        },
    )

    blocks_no = [b for b in plan_no_buffer.model_dump()["time_blocks"]
                 if b.get("block_type") != "fixed_event"]
    blocks_big = [b for b in plan_big_buffer.model_dump()["time_blocks"]
                  if b.get("block_type") != "fixed_event"]

    # With only 120 minutes and 60-min buffer between tasks,
    # the big-buffer plan should have fewer or equal task blocks
    assert len(blocks_big) <= len(blocks_no), (
        f"Buffer=60 should produce <= tasks than buffer=0. "
        f"Got {len(blocks_big)} vs {len(blocks_no)}"
    )


def test_preferences_from_db_override_global():
    """Verify that DB preferences are passed to the planning engine."""
    from backend.app.services.settings_service import SettingsService

    svc_settings = SettingsService()
    svc_settings.set_preference("max_deep_work_blocks", "0")

    prefs = svc_settings.get_preferences_for_planning()
    assert prefs["max_deep_work_blocks"] == 0, (
        f"Expected max_deep_work_blocks=0 from DB, got {prefs['max_deep_work_blocks']}"
    )

    # Clean up
    svc_settings.set_preference("max_deep_work_blocks", "3")


def test_capacity_ratio_constrains_output():
    """With capacity_ratio=0.1 on a narrow window, far fewer task blocks than ratio=1.0.

    Reproduction of P1: changing planning_capacity_ratio had no effect on output.
    """
    svc = _make_service()

    plan_full = svc.generate_daily_plan(
        date="2026-05-01",
        user_preferences={
            "wake_time": "08:00",
            "sleep_time": "23:00",
            "max_deep_work_blocks": 3,
            "buffer_minutes": 15,
            "planning_capacity_ratio": "1.0",
        },
    )

    plan_tiny = svc.generate_daily_plan(
        date="2026-05-01",
        user_preferences={
            "wake_time": "08:00",
            "sleep_time": "23:00",
            "max_deep_work_blocks": 3,
            "buffer_minutes": 15,
            "planning_capacity_ratio": "0.1",
        },
    )

    blocks_full = [b for b in plan_full.model_dump()["time_blocks"]
                   if b.get("block_type") != "fixed_event"]
    blocks_tiny = [b for b in plan_tiny.model_dump()["time_blocks"]
                   if b.get("block_type") != "fixed_event"]

    assert len(blocks_tiny) < len(blocks_full), (
        f"capacity_ratio=0.1 should produce fewer task blocks than 1.0. "
        f"Got {len(blocks_tiny)} vs {len(blocks_full)}"
    )


def test_risk_reflects_actual_schedule():
    """With max_deep_work_blocks=0, no energy_drain risk should appear.

    Reproduction of P2: risks said '深度工作块数 (2) 超过推荐上限 (0)'
    even though the actual schedule had 0 deep work blocks.
    """
    svc = _make_service()
    plan = svc.generate_daily_plan(
        date="2026-05-01",
        user_preferences={
            "wake_time": "08:00",
            "sleep_time": "23:00",
            "max_deep_work_blocks": 0,
            "buffer_minutes": 15,
        },
    )

    output = plan.model_dump()
    risks = output["risks"]
    energy_risks = [r for r in risks if r["risk_type"] == "energy_drain"]

    assert len(energy_risks) == 0, (
        f"With max_deep_work_blocks=0 and 0 deep blocks in schedule, "
        f"should have no energy_drain risk. Got: {energy_risks}"
    )


def test_mock_calendar_uses_requested_date():
    """Mock calendar events must be anchored to the requested date, not datetime.now().

    Reproduction of P2: requesting 2026-04-26 vs 2026-05-01 returned identical events.
    """
    connector = MockCalendarConnector()

    events_apr = connector.sync_events("2026-04-26", "2026-04-26")
    events_may = connector.sync_events("2026-05-01", "2026-05-01")

    # Events should exist for both dates
    assert len(events_apr) > 0
    assert len(events_may) > 0

    # But their timestamps should be different
    apr_dates = {e["start_at"][:10] for e in events_apr}
    may_dates = {e["start_at"][:10] for e in events_may}

    assert apr_dates == {"2026-04-26"}, f"April events should be on 2026-04-26, got {apr_dates}"
    assert may_dates == {"2026-05-01"}, f"May events should be on 2026-05-01, got {may_dates}"
    assert apr_dates != may_dates, "Events for different dates should have different timestamps"

