"""Tests for the CLI planning entry point."""

import pytest
from sqlmodel import SQLModel, create_engine

from run_daily_plan import build_cli_agent_and_input, generate_plan_for_cli

from backend.app.database import get_engine, set_engine
from backend.app.models.calendar_event import CalendarEvent  # noqa: F401
from backend.app.models.daily_plan import DailyPlan, PlanBlock  # noqa: F401
from backend.app.models.preference import AuditLog, PlanningRule, UserPreference  # noqa: F401
from backend.app.models.review import DailyReview  # noqa: F401
from backend.app.models.task import Task  # noqa: F401
from backend.app.schemas.calendar_schema import CalendarEventCreate, EventType
from backend.app.schemas.task_schema import EnergyType, TaskCreate
from backend.app.services.calendar_service import CalendarService
from backend.app.services.settings_service import SettingsService
from backend.app.services.task_service import TaskService


@pytest.fixture()
def isolated_cli_db():
    """Use a dedicated in-memory engine so CLI tests don't leak into shared session state."""
    original_engine = get_engine()
    test_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    set_engine(test_engine)
    SQLModel.metadata.create_all(test_engine)
    SettingsService().seed_defaults()
    try:
        yield
    finally:
        set_engine(original_engine)


def test_cli_db_mode_uses_saved_preferences(isolated_cli_db):
    """DB mode should load persisted planning preferences, not hardcoded mock values."""
    settings = SettingsService()
    settings.set_preference("planning_capacity_ratio", "0.25")

    try:
        _, input_data = build_cli_agent_and_input(date="2026-06-01", source="db")
        assert input_data["user_preferences"]["planning_capacity_ratio"] == 0.25
    finally:
        settings.set_preference("planning_capacity_ratio", "0.75")


def test_cli_db_mode_reads_real_tasks_and_events(isolated_cli_db):
    """DB mode should plan against tasks and events stored in SQLite."""
    unique_title = "CLI DB Flow Task"
    task_service = TaskService()
    calendar_service = CalendarService()

    task_service.create(TaskCreate(
        title=unique_title,
        importance=5,
        urgency=5,
        estimated_minutes=30,
        energy_type=EnergyType.NORMAL,
        difficulty=2,
        due_at="2026-06-01T18:00:00",
    ))
    calendar_service.create(CalendarEventCreate(
        title="CLI DB Morning Class",
        start_at="2026-06-01T08:00:00",
        end_at="2026-06-01T09:00:00",
        event_type=EventType.CLASS,
    ))

    plan = generate_plan_for_cli(date="2026-06-01", source="db")
    titles = {task["title"] for task in plan.get("top_3", [])}
    titles.update(block["title"] for block in plan.get("time_blocks", []) if block.get("title"))

    assert unique_title in titles
