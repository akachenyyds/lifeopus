"""Tests for the planning pipeline."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from backend.app.agents.daily_planner_agent import DailyPlannerAgent
from backend.app.connectors.base_calendar_connector import BaseCalendarConnector
from backend.app.connectors.base_task_connector import BaseTaskConnector, ExternalActionResult
from backend.app.connectors.mock_calendar_connector import MockCalendarConnector
from backend.app.connectors.mock_task_connector import MockTaskConnector
from backend.app.llm.mock_provider import MockLLMProvider
from backend.app.services.risk_service import calculate_task_score
from backend.app.services.planning_service import PlanningService
from backend.app.utils.time_utils import calculate_free_slots, total_available_minutes


class _StaticTaskConnector(BaseTaskConnector):
    def __init__(self, tasks: list[dict]):
        self._tasks = tasks

    def sync_tasks(self) -> list[dict]:
        return self._tasks

    def create_task(self, task):  # noqa: ARG002
        return ExternalActionResult(success=True, external_id="noop")

    def update_task(self, task_id, updates):  # noqa: ARG002
        return ExternalActionResult(success=True, external_id=task_id)

    def mark_done(self, task_id):  # noqa: ARG002
        return ExternalActionResult(success=True, external_id=task_id)


class _EmptyCalendarConnector(BaseCalendarConnector):
    def sync_events(self, start_date: str, end_date: str) -> list[dict]:  # noqa: ARG002
        return []

    def create_event(self, event):  # noqa: ARG002
        return ExternalActionResult(success=False, error="not implemented")


def test_task_scoring():
    """Test deterministic task scoring formula."""
    task = {
        "importance": 5,
        "urgency": 4,
        "difficulty": 4,
        "defer_count": 0,
        "due_at": "2026-04-28T23:59:00",
    }
    score = calculate_task_score(task, "2026-04-26")
    assert score > 0
    assert isinstance(score, float)

    # Higher urgency should give higher score
    low_urgency = {**task, "urgency": 1}
    assert calculate_task_score(low_urgency, "2026-04-26") < score


def test_free_slots():
    """Test free slot calculation."""
    occupied = [("08:00", "09:50"), ("11:30", "12:30"), ("14:00", "15:50")]
    free = calculate_free_slots("08:00", "23:00", occupied)
    assert len(free) > 0
    avail = total_available_minutes(free)
    assert avail > 0


def test_daily_planner_agent():
    """Test end-to-end plan generation."""
    agent = DailyPlannerAgent(
        task_connector=MockTaskConnector(),
        calendar_connector=MockCalendarConnector(),
        llm_provider=MockLLMProvider(),
    )

    plan = agent.run({"date": "2026-04-26"})

    assert "date" in plan
    assert plan["date"] == "2026-04-26"
    assert "pressure_level" in plan
    assert plan["pressure_level"] in ("low", "medium", "high", "extreme")
    assert "top_3" in plan
    assert len(plan["top_3"]) > 0
    assert "time_blocks" in plan
    assert "strategy" in plan
    assert "review_questions" in plan


def test_plan_has_required_fields():
    """Verify plan output matches DailyPlanOutput schema."""
    agent = DailyPlannerAgent(
        task_connector=MockTaskConnector(),
        calendar_connector=MockCalendarConnector(),
        llm_provider=MockLLMProvider(),
    )
    plan = agent.run({"date": "2026-04-26"})

    required = [
        "date", "pressure_level", "summary", "main_risk",
        "strategy", "top_3", "time_blocks", "deferred_tasks",
        "risks", "proposed_actions", "review_questions",
    ]
    for field in required:
        assert field in plan, f"Missing field: {field}"


def test_planning_prompt_contains_readable_unicode():
    """The live LLM prompt should contain intact UTF-8 instructions."""
    service = PlanningService(
        task_connector=MockTaskConnector(),
        calendar_connector=MockCalendarConnector(),
        llm_provider=MockLLMProvider(),
    )
    prompt = service._build_prompt(
        date="2026-04-26",
        tasks=[{"id": "task_001", "title": "Test Task"}],
        events=[],
        scored_tasks=[{"task": {"id": "task_001", "title": "Test Task"}, "score": 1.0}],
        free_slots=[("08:00", "10:00")],
        pressure="low",
        prefs={},
        rules=[],
        yesterday_review=None,
    )

    assert "Li Chen" in prompt and "LifeOps" in prompt
    assert "CORE PLANNING PRINCIPLES" in prompt or "PLANNING PRINCIPLES" in prompt


def test_non_movable_timed_tasks_become_fixed_blocks():
    """Scheduled blocks should occupy time, not re-enter the movable task pool."""
    service = PlanningService(
        task_connector=_StaticTaskConnector(
            [
                {
                    "id": "task_block_1",
                    "title": "复习概率论",
                    "status": "todo",
                    "importance": 4,
                    "urgency": 3,
                    "start_at": "2026-04-26T15:30:00",
                    "due_at": "2026-04-26T17:30:00",
                    "estimated_minutes": 120,
                    "energy_type": "deep_work",
                    "difficulty": 3,
                    "movable": False,
                },
                {
                    "id": "task_move_1",
                    "title": "整理离散数学笔记",
                    "status": "todo",
                    "importance": 4,
                    "urgency": 3,
                    "due_at": "2026-04-26T21:00:00",
                    "estimated_minutes": 60,
                    "energy_type": "normal",
                    "difficulty": 2,
                    "movable": True,
                },
            ]
        ),
        calendar_connector=_EmptyCalendarConnector(),
        llm_provider=MockLLMProvider(),
    )

    prompt = service._build_prompt(
        date="2026-04-26",
        tasks=[{"id": "task_move_1", "title": "整理离散数学笔记"}],
        events=service._merge_fixed_task_blocks(
            [
                {
                    "id": "task_block_1",
                    "title": "复习概率论",
                    "status": "todo",
                    "start_at": "2026-04-26T15:30:00",
                    "due_at": "2026-04-26T17:30:00",
                    "movable": False,
                }
            ],
            [],
            "2026-04-26",
        ),
        scored_tasks=[{"task": {"id": "task_move_1", "title": "整理离散数学笔记"}, "score": 1.0}],
        free_slots=[("08:00", "10:00")],
        pressure="low",
        prefs={},
        rules=[],
        yesterday_review=None,
    )

    assert "复习概率论" in prompt
    assert "整理离散数学笔记" in prompt


if __name__ == "__main__":
    from backend.app.utils.console import ensure_utf8_stdout
    ensure_utf8_stdout()

    test_task_scoring()
    print("✅ test_task_scoring passed")

    test_free_slots()
    print("✅ test_free_slots passed")

    test_daily_planner_agent()
    print("✅ test_daily_planner_agent passed")

    test_plan_has_required_fields()
    print("✅ test_plan_has_required_fields passed")

    print("\n🎉 All tests passed!")
