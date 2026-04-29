"""Runtime tests for the LifeOps MCP adapter layer."""

from __future__ import annotations

from sqlmodel import Session

from backend.app.database import get_engine
from backend.app.models.auto_reflection import AutoReflection
from backend.app.services.goal_service import get_goal_service
from mcp_server.server import mcp


def _tool(name: str):
    return mcp._tool_manager._tools[name].fn


def test_tasks_tools_round_trip():
    create = _tool("tasks_create")
    list_tasks = _tool("tasks_list")
    update = _tool("tasks_update")
    complete = _tool("tasks_complete")

    create_result = create(
        title="MCP runtime task",
        due_at="2026-05-02T18:00:00",
        estimated_minutes=45,
        sync_dida=False,
    )
    assert "Created task" in create_result

    list_result = list_tasks(status="todo", limit=10)
    assert "MCP runtime task" in list_result

    update_result = update(
        keyword="MCP runtime task",
        title="MCP runtime task updated",
        importance=5,
    )
    assert "Updated" in update_result

    complete_result = complete(
        keyword="MCP runtime task updated",
        actual_minutes=40,
        sync_dida=False,
    )
    assert "Marked" in complete_result


def test_calendar_plan_review_and_memory_tools():
    create_task = _tool("tasks_create")
    create_calendar = _tool("calendar_create")
    generate_plan = _tool("plans_generate")
    get_plan = _tool("plans_get")
    submit_review = _tool("reviews_submit")
    list_reviews = _tool("reviews_list")
    user_profile = _tool("memory_user_profile")
    user_model = _tool("memory_user_model")
    recent_reflections = _tool("memory_recent_reflections")

    create_task(
        title="Plan task for MCP",
        due_at="2026-05-03T20:00:00",
        estimated_minutes=60,
        sync_dida=False,
    )
    create_calendar(
        title="MCP meeting",
        start_at="2026-05-03T09:00:00",
        end_at="2026-05-03T10:00:00",
        event_type="meeting",
    )

    generated = generate_plan("2026-05-03")
    assert "Plan ID:" in generated
    assert "Date: 2026-05-03" in generated

    fetched = get_plan("2026-05-03")
    assert "Date: 2026-05-03" in fetched

    saved_review = submit_review(
        date="2026-05-03",
        energy_level=4,
        main_failure_reason="none",
        review_text="Solid day.",
    )
    assert "Saved review" in saved_review

    reviews = list_reviews(limit=5)
    assert "2026-05-03" in reviews

    assert "Name:" in user_profile()
    assert "最近执行画像" in user_model(7)

    with Session(get_engine()) as session:
        session.add(
            AutoReflection(
                id="reflection_test_1",
                source_type="task",
                source_id="task_test",
                source_title="Plan task for MCP",
                telegram_user_id="test",
                scheduled_for="2026-05-03T21:00:00",
                prompt_text="How did it go?",
                answered_at="2026-05-03T21:05:00",
                response_text="It went well.",
            )
        )
        session.commit()

    reflections = recent_reflections(limit=5)
    assert "It went well." in reflections


def test_goal_tools_runtime():
    summary = _tool("goals_summary")
    update_progress = _tool("goals_update_progress")

    goal = get_goal_service().create_goal(
        title="MCP Runtime Goal",
        category="personal",
        priority="medium",
    )

    updated = update_progress("MCP Runtime Goal", 55)
    assert "55%" in updated

    goal_summary = summary()
    assert goal.title in goal_summary


def test_personal_tools_runtime():
    record_state = _tool("lifeops_record_state")
    today_brief = _tool("lifeops_today_brief")
    prefs_brief = _tool("lifeops_preferences_brief")
    weekly_brief = _tool("lifeops_weekly_brief")
    next_focus = _tool("lifeops_next_focus")
    review_prep = _tool("lifeops_review_prep")
    interrupt_recovery = _tool("lifeops_interrupt_recovery")
    tomorrow_prep = _tool("lifeops_tomorrow_prep")
    create_task = _tool("tasks_create")
    complete_task = _tool("tasks_complete")
    create_calendar = _tool("calendar_create")
    generate_plan = _tool("plans_generate")

    create_task(
        title="Today brief task",
        due_at="2026-05-04T19:00:00",
        estimated_minutes=50,
        sync_dida=False,
    )
    create_task(
        title="Overdue focus task",
        due_at="2026-05-03T10:00:00",
        estimated_minutes=30,
        importance=5,
        urgency=5,
        sync_dida=False,
    )
    create_calendar(
        title="Morning class",
        start_at="2026-05-04T09:00:00",
        end_at="2026-05-04T10:00:00",
        event_type="study",
    )

    state_result = record_state(
        raw_text="Feeling a bit tired but still workable.",
        mood_label="tired",
        energy_level=2,
        stress_level=3,
        date="2026-05-04",
    )
    assert "Recorded state" in state_result

    daily = today_brief(date="2026-05-04")
    assert "Date: 2026-05-04" in daily
    assert "Today brief task" in daily
    assert "Latest state:" in daily

    prefs = prefs_brief()
    assert "Planning preferences:" in prefs
    assert "planning_capacity_ratio" in prefs

    focus = next_focus(date="2026-05-04", now_time="08:30")
    assert "Recommended next focus:" in focus

    generate_plan("2026-05-04")
    focus_during_event = next_focus(date="2026-05-04", now_time="09:15")
    assert "fixed commitment" in focus_during_event

    complete_task(
        keyword="Today brief task",
        actual_minutes=45,
        sync_dida=False,
    )
    review = review_prep(date="2026-05-04")
    assert "Review prep for 2026-05-04" in review
    assert "Completed tasks:" in review

    recovery = interrupt_recovery(
        date="2026-05-04",
        now_time="10:30",
        available_minutes=20,
        interruption_note="Lost momentum after class.",
    )
    assert "Recovery plan for 2026-05-04 at 10:30" in recovery
    assert "Restart step:" in recovery

    create_task(
        title="Tomorrow exam prep",
        due_at="2026-05-05T20:00:00",
        estimated_minutes=90,
        energy_type="deep_work",
        sync_dida=False,
    )
    create_calendar(
        title="Tomorrow lecture",
        start_at="2026-05-05T08:30:00",
        end_at="2026-05-05T10:00:00",
        event_type="study",
    )
    tomorrow = tomorrow_prep(date="2026-05-05")
    assert "Tomorrow prep for 2026-05-05" in tomorrow
    assert "Tonight's setup actions:" in tomorrow

    weekly = weekly_brief(week_end="2026-05-04")
    assert "Week:" in weekly
    assert "Tasks completed:" in weekly
