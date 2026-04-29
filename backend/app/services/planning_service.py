"""Planning service \u2014 the core orchestrator.

Coordinates between connectors, risk service, time utils, and the LLM provider
to produce a structured daily plan.
"""

import json
import uuid
from datetime import datetime

from backend.app.config import settings
from backend.app.connectors.base_calendar_connector import BaseCalendarConnector
from backend.app.connectors.base_task_connector import BaseTaskConnector
from backend.app.llm.base_provider import BaseLLMProvider
from backend.app.schemas.plan_schema import DailyPlanOutput
from backend.app.services.risk_service import (
    assess_daily_pressure,
    calculate_task_score,
    identify_risks,
)
from backend.app.utils.time_utils import (
    calculate_free_slots,
    extract_time_from_iso,
    slot_duration_minutes,
    total_available_minutes,
)


class PlanningService:
    """Orchestrates daily plan generation.

    Flow:
    1. Fetch tasks and events from connectors
    2. Calculate available time slots
    3. Score and rank tasks (deterministic)
    4. Assess pressure level (deterministic)
    5. Generate plan via LLM or rule engine
    6. Validate and return structured output
    """

    def __init__(
        self,
        task_connector: BaseTaskConnector,
        calendar_connector: BaseCalendarConnector,
        llm_provider: BaseLLMProvider,
    ):
        self.task_connector = task_connector
        self.calendar_connector = calendar_connector
        self.llm_provider = llm_provider

    def generate_daily_plan(
        self,
        date: str,
        user_preferences: dict | None = None,
        planning_rules: list[str] | None = None,
        yesterday_review: dict | None = None,
    ) -> DailyPlanOutput:
        """Generate a complete daily plan for the given date.

        Args:
            date: Target date in YYYY-MM-DD format
            user_preferences: User configuration overrides
            planning_rules: Active planning rules
            yesterday_review: Previous day's review data

        Returns:
            Validated DailyPlanOutput
        """
        prefs = user_preferences or {}
        rules = planning_rules or []

        # --- Step 1: Fetch data ---
        raw_tasks = self.task_connector.sync_tasks()
        raw_events = self.calendar_connector.sync_events(date, date)
        raw_events = self._merge_fixed_task_blocks(raw_tasks, raw_events, date)

        # Merge course timetable into events as fixed blocks
        from backend.app.data.timetable import get_classes_for_weekday
        weekday = datetime.strptime(date, "%Y-%m-%d").weekday()
        classes = get_classes_for_weekday(weekday)
        class_events = [
            {
                "title": c["name"],
                "start_at": f"{date}T{c['start']}:00",
                "end_at": f"{date}T{c['end']}:00",
                "type": "class",
                "location": c.get("location", ""),
                "movable": False,
            }
            for c in classes
        ]
        raw_events = class_events + raw_events

        # Filter to active (non-done) tasks
        tasks = [
            t
            for t in raw_tasks
            if t.get("status", "todo") in ("todo", "in_progress") and t.get("movable", True)
        ]

        # --- Step 2: Calculate available time ---
        wake_time = prefs.get("wake_time", settings.default_wake_time)
        sleep_time = prefs.get("sleep_time", settings.default_sleep_time)

        occupied_slots = [
            (extract_time_from_iso(e["start_at"]), extract_time_from_iso(e["end_at"]))
            for e in raw_events
        ]
        free_slots = calculate_free_slots(wake_time, sleep_time, occupied_slots)
        avail_minutes = total_available_minutes(free_slots)

        # Apply capacity ratio \u2014 don't plan more than 75% of available time
        capacity_ratio = float(prefs.get("planning_capacity_ratio", settings.planning_capacity_ratio))
        effective_capacity = int(avail_minutes * capacity_ratio)

        # Read constraints from user preferences (DB), fall back to global settings
        max_deep_work = int(prefs.get("max_deep_work_blocks", settings.max_deep_work_blocks))
        buffer_min = int(prefs.get("buffer_minutes", settings.buffer_minutes))

        # --- Step 3: Score and rank tasks ---
        scored_tasks = []
        for t in tasks:
            score = calculate_task_score(t, date)
            scored_tasks.append({"task": t, "score": score})
        scored_tasks.sort(key=lambda x: x["score"], reverse=True)

        # --- Step 4: Assess pressure ---
        total_estimated = sum((t["task"].get("estimated_minutes") or 60) for t in scored_tasks)
        pressure = assess_daily_pressure(tasks, avail_minutes, date)

        # --- Step 5: Select tasks within capacity ---
        selected_tasks = []
        remaining_capacity = effective_capacity
        deep_work_count = 0

        for st in scored_tasks:
            task = st["task"]
            est = task.get("estimated_minutes") or 60

            # Check deep work limit (from user preferences, NOT global settings)
            if task.get("energy_type") == "deep_work":
                if deep_work_count >= max_deep_work:
                    continue
                deep_work_count += 1

            if est <= remaining_capacity:
                selected_tasks.append(st)
                remaining_capacity -= est
            elif remaining_capacity >= 30:
                # Partial fit \u2014 include with reduced scope
                selected_tasks.append(st)
                remaining_capacity = 0

            if remaining_capacity <= 0:
                break

        # Deferred = scored but not selected
        selected_ids = {st["task"].get("id") for st in selected_tasks}
        deferred_tasks = [st for st in scored_tasks if st["task"].get("id") not in selected_ids]

        # --- Step 6: Generate plan via LLM provider ---
        # CRITICAL: pass selected_tasks (capacity-filtered), NOT all tasks.
        # This is what enforces planning_capacity_ratio on the final output.
        prompt = self._build_prompt(
            date=date,
            tasks=[st["task"] for st in selected_tasks],
            events=raw_events,
            scored_tasks=selected_tasks,
            free_slots=free_slots,
            pressure=pressure,
            prefs=prefs,
            rules=rules,
            yesterday_review=yesterday_review,
        )

        plan_dict = self.llm_provider.generate_structured(prompt, "DailyPlanOutput")

        # --- Step 7: Validate output ---
        try:
            plan = DailyPlanOutput(**plan_dict)
        except Exception as e:
            # Fallback: build minimal plan from deterministic data
            plan = self._build_fallback_plan(
                date, selected_tasks, raw_events, pressure, total_estimated, avail_minutes
            )

        return plan

    def _build_prompt(
        self,
        date: str,
        tasks: list[dict],
        events: list[dict],
        scored_tasks: list[dict],
        free_slots: list[tuple[str, str]],
        pressure: str,
        prefs: dict,
        rules: list[str],
        yesterday_review: dict | None,
    ) -> str:
        """Build the prompt for the LLM provider."""
        from backend.app.data.user_profile import get_profile_summary
        from backend.app.data.timetable import format_today_schedule
        from backend.app.services.goal_service import get_goal_service
        from backend.app.services.memory_service import get_memory_service
        from backend.app.prompts.planning_prompt import build_planning_prompt

        # Build execution memory from MemoryService
        try:
            user_model = get_memory_service().get_user_model(window_days=7)
            execution_memory = user_model.to_prompt_block()
        except Exception:
            execution_memory = ""

        input_data = {
            "date": date,
            "tasks": tasks,
            "events": events,
            "free_slots": [{"start": s, "end": e} for s, e in free_slots],
            "pressure_level": pressure,
            "task_scores": [
                {"task_id": st["task"].get("id"), "title": st["task"]["title"], "score": st["score"]}
                for st in scored_tasks[:10]
            ],
            "user_preferences": prefs,
            "planning_rules": rules,
            "yesterday_review": yesterday_review,
        }

        weekday = datetime.strptime(date, "%Y-%m-%d").weekday()

        return build_planning_prompt(
            user_name=prefs.get('name', 'Li Chen'),
            profile_summary=get_profile_summary(),
            today_schedule=format_today_schedule(weekday),
            goals_summary=get_goal_service().get_goals_summary(),
            max_deep_work=int(prefs.get('max_deep_work_blocks', settings.max_deep_work_blocks)),
            buffer_min=int(prefs.get('buffer_minutes', settings.buffer_minutes)),
            input_data=input_data,
            execution_memory=execution_memory,
        )

    def _merge_fixed_task_blocks(self, raw_tasks: list[dict], raw_events: list[dict], date: str) -> list[dict]:
        """Treat non-movable timed tasks as occupied calendar blocks for planning."""
        merged = list(raw_events)
        for task in raw_tasks:
            if task.get("movable", True):
                continue
            start_at = task.get("start_at")
            end_at = task.get("due_at")
            if not start_at or not end_at:
                continue
            if start_at[:10] > date or end_at[:10] < date:
                continue
            merged.append(
                {
                    "id": task.get("id"),
                    "title": task.get("title", ""),
                    "start_at": start_at,
                    "end_at": end_at,
                    "type": "scheduled_task",
                    "location": task.get("project", ""),
                    "movable": False,
                }
            )
        return merged

    def _build_fallback_plan(
        self,
        date: str,
        selected_tasks: list[dict],
        events: list[dict],
        pressure: str,
        total_estimated: int,
        avail_minutes: int,
    ) -> DailyPlanOutput:
        """Build a minimal valid plan when LLM output fails validation."""
        top_3 = []
        for st in selected_tasks[:3]:
            t = st["task"]
            top_3.append({
                "task_id": t.get("id", "unknown"),
                "title": t["title"],
                "reason": f"\u7efc\u5408\u8bc4\u5206 {st['score']:.1f}",
                "minimum_success_criteria": "\u5b8c\u6210\u6838\u5fc3\u5185\u5bb9",
                "estimated_minutes": t.get("estimated_minutes") or 60,
            })

        return DailyPlanOutput(
            date=date,
            pressure_level=pressure,
            summary=f"\u4eca\u65e5 {len(selected_tasks)} \u4e2a\u4efb\u52a1\uff0c\u603b\u4f30\u65f6 {total_estimated}min\uff0c\u53ef\u7528 {avail_minutes}min\u3002",
            main_risk="LLM \u8f93\u51fa\u89e3\u6790\u5931\u8d25\uff0c\u4f7f\u7528\u4e86\u5146\u5e95\u8ba1\u5212\u3002",
            strategy="\u6309\u8bc4\u5206\u987a\u5e8f\u6267\u884c\uff0c\u4f18\u5148\u4fdd DDL\u3002",
            top_3=top_3,
            time_blocks=[],
            deferred_tasks=[],
            risks=[],
            proposed_actions=[],
            review_questions=["\u4eca\u5929\u54ea\u4e2a\u4efb\u52a1\u6700\u5bb9\u6613\u5931\u8d25\uff1f"],
        )
