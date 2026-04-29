"""End-to-end test for the v0.1 complete flow.

Tests the full cycle:
  create tasks -> generate plan -> submit review -> check review influences next plan

Usage:
    python -c "import backend.tests.test_e2e_flow; backend.tests.test_e2e_flow.run()"
    or:
    python backend/tests/test_e2e_flow.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from backend.app.database import init_db
from backend.app.schemas.calendar_schema import CalendarEventCreate
from backend.app.schemas.review_schema import DailyReviewInput, FailureReason, TaskCompletion
from backend.app.schemas.task_schema import EnergyType, TaskCreate
from backend.app.services.calendar_service import CalendarService
from backend.app.services.review_service import ReviewService
from backend.app.services.settings_service import SettingsService
from backend.app.services.task_service import TaskService

# Import all models so SQLModel registers their tables
from backend.app.models.task import Task  # noqa: F401
from backend.app.models.calendar_event import CalendarEvent  # noqa: F401
from backend.app.models.daily_plan import DailyPlan, PlanBlock  # noqa: F401
from backend.app.models.review import DailyReview  # noqa: F401
from backend.app.models.preference import UserPreference, PlanningRule, AuditLog  # noqa: F401

# Use in-memory SQLite for tests
from backend.app.database import set_engine
from sqlmodel import SQLModel, create_engine

test_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
set_engine(test_engine)
SQLModel.metadata.create_all(test_engine)


def test_full_flow():
    """Test the complete LifeOps flow."""
    print("=" * 60)
    print("  LifeOps Agent v0.1 - End-to-End Flow Test")
    print("=" * 60)

    # Re-create tables in memory
    SQLModel.metadata.create_all(test_engine)

    task_svc = TaskService()
    cal_svc = CalendarService()
    review_svc = ReviewService()
    settings_svc = SettingsService()

    # --- Step 1: Seed settings ---
    print("\n[1/6] Seeding settings...")
    settings_svc.seed_defaults()
    prefs = settings_svc.get_preferences_for_planning()
    assert prefs["wake_time"] == "07:00"
    rules = settings_svc.get_active_rules()
    assert len(rules) > 0
    print(f"  Preferences: {prefs}")
    print(f"  Rules: {len(rules)} active")

    # --- Step 2: Create tasks ---
    print("\n[2/6] Creating tasks...")
    t1 = task_svc.create(TaskCreate(
        title="Math HW", importance=5, urgency=5,
        due_at="2026-04-27T08:00:00",
        estimated_minutes=90, energy_type=EnergyType.DEEP_WORK, difficulty=4,
    ))
    t2 = task_svc.create(TaskCreate(
        title="Read paper", importance=3, urgency=2,
        estimated_minutes=60, energy_type=EnergyType.NORMAL, difficulty=2,
    ))
    t3 = task_svc.create(TaskCreate(
        title="AI exploration", importance=2, urgency=1,
        estimated_minutes=45, energy_type=EnergyType.LIGHT, difficulty=1,
    ))
    tasks = task_svc.list_all()
    assert len(tasks) == 3
    print(f"  Created {len(tasks)} tasks")

    # --- Step 3: Create calendar events ---
    print("\n[3/6] Creating calendar events...")
    cal_svc.create(CalendarEventCreate(
        title="Class", start_at="2026-04-26T14:00:00",
        end_at="2026-04-26T15:50:00", event_type="class",
    ))
    events = cal_svc.list_all()
    assert len(events) == 1
    print(f"  Created {len(events)} events")

    # --- Step 4: Generate plan (using DB connectors) ---
    print("\n[4/6] Generating daily plan from DB data...")
    from backend.app.agents.daily_planner_agent import DailyPlannerAgent
    from backend.app.connectors.db_calendar_connector import DbCalendarConnector
    from backend.app.connectors.db_task_connector import DbTaskConnector
    from backend.app.llm.mock_provider import MockLLMProvider

    agent = DailyPlannerAgent(
        task_connector=DbTaskConnector(),
        calendar_connector=DbCalendarConnector(),
        llm_provider=MockLLMProvider(),
    )
    plan = agent.run({
        "date": "2026-04-26",
        "user_preferences": prefs,
        "planning_rules": rules,
    })

    assert plan["date"] == "2026-04-26"
    assert plan["pressure_level"] in ("low", "medium", "high", "extreme")
    assert len(plan["top_3"]) > 0
    print(f"  Pressure: {plan['pressure_level']}")
    print(f"  Top 3: {[t['title'] for t in plan['top_3']]}")

    # --- Step 5: Submit review ---
    print("\n[5/6] Submitting nightly review...")
    review_output = review_svc.submit_review(DailyReviewInput(
        date="2026-04-26",
        energy_level=3,
        task_completions=[
            TaskCompletion(
                task_id=t1.id, completed=True,
                actual_minutes=130,  # Took 40min longer than estimated 90min
            ),
            TaskCompletion(
                task_id=t2.id, completed=False,
                failure_reason=FailureReason.DISTRACTION,
                notes="Watched Bilibili for 2 hours",
            ),
            TaskCompletion(
                task_id=t3.id, completed=False,
                failure_reason=FailureReason.LOW_ENERGY,
            ),
        ],
        overall_notes="Started strong but lost focus after dinner",
        distraction_apps=["Bilibili"],
    ))

    assert review_output.completion_rate == round(1 / 3, 2)
    assert review_output.total_planned_tasks == 3
    assert review_output.total_completed_tasks == 1
    assert len(review_output.lessons) > 0
    assert len(review_output.tomorrow_adjustments) > 0
    print(f"  Completion rate: {review_output.completion_rate:.0%}")
    print(f"  Main failure: {review_output.main_failure_reason}")
    print(f"  Lessons: {review_output.lessons}")
    print(f"  Adjustments: {review_output.tomorrow_adjustments}")

    # --- Step 6: Verify review context is available for next day ---
    print("\n[6/6] Checking review context for next day planning...")
    yesterday = review_svc.get_yesterday_review("2026-04-27")
    assert yesterday is not None
    assert yesterday["date"] == "2026-04-26"
    assert yesterday["completion_rate"] == review_output.completion_rate
    print(f"  Yesterday review loaded: {yesterday['date']}")
    print(f"  Lessons available: {len(yesterday['lessons'])}")

    # Verify task was updated
    updated_t1 = task_svc.get(t1.id)
    assert updated_t1.status == "done"
    assert updated_t1.actual_minutes == 130
    print(f"  Task '{updated_t1.title}' status: {updated_t1.status}, actual: {updated_t1.actual_minutes}min")

    print("\n" + "=" * 60)
    print("  ALL CHECKS PASSED!")
    print("=" * 60)


def run():
    test_full_flow()


if __name__ == "__main__":
    from backend.app.utils.console import ensure_utf8_stdout
    ensure_utf8_stdout()
    test_full_flow()
