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
