"""High-value personal operating system tools for Hermes."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from mcp.server.fastmcp import FastMCP
from sqlmodel import select

from backend.app.database import get_session
from backend.app.models.daily_plan import DailyPlan
from backend.app.models.review import DailyReview
from backend.app.models.task import Task
from backend.app.services.calendar_service import CalendarService
from backend.app.services.daily_state_service import DailyStateService
from backend.app.services.review_service import ReviewService
from backend.app.services.settings_service import SettingsService
from backend.app.services.task_service import TaskService
from backend.app.services.weekly_review_service import WeeklyReviewService


def register(mcp: FastMCP) -> None:
    """Register higher-level personal coordination tools."""

    @mcp.tool()
    def lifeops_today_brief(date: str | None = None, include_completed: bool = False) -> str:
        """Return a compact daily snapshot for planning and coaching."""
        target_date = date or datetime.now().strftime("%Y-%m-%d")
        settings_service = SettingsService()
        prefs = settings_service.get_preferences_for_planning()
        rules = settings_service.get_active_rules()[:5]

        state_service = DailyStateService()
        signals = state_service.get_signals_for_date(target_date)
        overrides = state_service.get_planning_overrides(target_date, prefs)

        tasks = TaskService().list_all(active_only=False)
        events = CalendarService().list_for_date(target_date)
        today_tasks, overdue_tasks = _select_relevant_tasks(
            tasks,
            target_date=target_date,
            include_completed=include_completed,
        )
        saved_plan = _get_latest_plan_for_date(target_date)
        yesterday_review = ReviewService().get_yesterday_review(target_date)

        lines = [
            f"Date: {target_date}",
            f"Wake/Sleep: {prefs.get('wake_time')} - {prefs.get('sleep_time')}",
            (
                "Planning limits: "
                f"capacity_ratio={overrides.get('planning_capacity_ratio', prefs.get('planning_capacity_ratio'))}, "
                f"max_deep_work={overrides.get('max_deep_work_blocks', prefs.get('max_deep_work_blocks'))}, "
                f"buffer_minutes={prefs.get('buffer_minutes')}"
            ),
        ]

        if signals:
            latest = signals[0]
            lines.append(
                "Latest state: "
                f"mood={latest.mood_label or 'n/a'}, "
                f"energy={latest.energy_level if latest.energy_level is not None else 'n/a'}/5, "
                f"stress={latest.stress_level if latest.stress_level is not None else 'n/a'}/5"
            )
            if overrides.get("daily_state_note"):
                lines.append(f"State note: {overrides['daily_state_note']}")
        else:
            lines.append("Latest state: no state signal recorded for this date.")

        if saved_plan is not None:
            lines.append(f"Saved plan: {saved_plan.get('summary', 'available')} | pressure={saved_plan.get('pressure_level', 'unknown')}")
        else:
            lines.append("Saved plan: none yet.")

        if yesterday_review:
            lines.append(
                "Previous review: "
                f"completion_rate={yesterday_review.get('completion_rate', 'n/a')}, "
                f"main_failure={yesterday_review.get('main_failure_reason') or 'n/a'}"
            )

        lines.append("Today's focus tasks:")
        if today_tasks:
            lines.extend(_format_task(task) for task in today_tasks[:5])
        else:
            lines.append("- No active tasks specifically tied to today.")

        if overdue_tasks:
            lines.append("Overdue tasks:")
            lines.extend(_format_task(task) for task in overdue_tasks[:3])

        lines.append("Today's calendar:")
        if events:
            for event in events[:6]:
                lines.append(
                    f"- {event.start_at[11:16]}-{event.end_at[11:16]} {event.title}"
                    + (f" @ {event.location}" if event.location else "")
                )
        else:
            lines.append("- No calendar events recorded.")

        if rules:
            lines.append("Top planning rules:")
            for rule in rules:
                lines.append(f"- {rule}")

        return "\n".join(lines)

    @mcp.tool()
    def lifeops_record_state(
        raw_text: str,
        mood_label: str | None = None,
        energy_level: int | None = None,
        stress_level: int | None = None,
        date: str | None = None,
    ) -> str:
        """Record a daily state signal so later plans can adapt to mood/energy."""
        if energy_level is not None and not 1 <= energy_level <= 5:
            return "energy_level must be between 1 and 5."
        if stress_level is not None and not 1 <= stress_level <= 5:
            return "stress_level must be between 1 and 5."

        service = DailyStateService()
        signal = service.record_signal(
            source="mcp",
            raw_text=raw_text,
            mood_label=mood_label,
            energy_level=energy_level,
            stress_level=stress_level,
            date=date,
        )
        overrides = service.get_planning_overrides(
            signal.date,
            SettingsService().get_preferences_for_planning(),
        )
        return (
            f"Recorded state for {signal.date}. "
            f"mood={signal.mood_label or 'n/a'}, "
            f"energy={signal.energy_level if signal.energy_level is not None else 'n/a'}/5, "
            f"stress={signal.stress_level if signal.stress_level is not None else 'n/a'}/5. "
            f"Planning override snapshot: capacity_ratio={overrides.get('planning_capacity_ratio', 'unchanged')}, "
            f"max_deep_work={overrides.get('max_deep_work_blocks', 'unchanged')}."
        )

    @mcp.tool()
    def lifeops_preferences_brief() -> str:
        """Return the planning preferences and active rules Hermes should respect."""
        settings_service = SettingsService()
        planning_prefs = settings_service.get_preferences_for_planning()
        all_prefs = settings_service.get_all_preferences()
        rules = settings_service.get_active_rules()

        lines = [
            "Planning preferences:",
            f"- wake_time={planning_prefs.get('wake_time')}",
            f"- sleep_time={planning_prefs.get('sleep_time')}",
            f"- max_deep_work_blocks={planning_prefs.get('max_deep_work_blocks')}",
            f"- buffer_minutes={planning_prefs.get('buffer_minutes')}",
            f"- planning_capacity_ratio={planning_prefs.get('planning_capacity_ratio')}",
        ]

        extra_keys = ["preferred_study_style", "distractor_apps"]
        for key in extra_keys:
            if key in all_prefs:
                lines.append(f"- {key}={all_prefs[key]}")

        if rules:
            lines.append("Active planning rules:")
            for rule in rules[:8]:
                lines.append(f"- {rule}")
        else:
            lines.append("Active planning rules: none.")

        return "\n".join(lines)

    @mcp.tool()
    def lifeops_weekly_brief(week_end: str | None = None) -> str:
        """Return a compact weekly review summary for coaching and adjustment."""
        target_week_end = week_end or datetime.now().strftime("%Y-%m-%d")
        report = WeeklyReviewService().generate_weekly_review(target_week_end)

        lines = [
            f"Week: {report['week_start']} -> {report['week_end']}",
            f"Days with reviews: {report['days_with_reviews']}",
            f"Tasks completed: {report['total_tasks_completed']}",
            f"Average completion rate: {report['avg_completion_rate']:.0%}",
            f"Average energy level: {report['avg_energy_level']:.1f}/5",
            f"Most common failure: {report.get('most_common_failure') or 'n/a'}",
        ]

        worst_day = report.get("worst_day")
        if worst_day:
            rate = worst_day.get("completion_rate")
            rate_text = f"{rate:.0%}" if isinstance(rate, (int, float)) else "n/a"
            lines.append(f"Worst day: {worst_day.get('date')} ({rate_text})")

        insights = report.get("insights") or []
        if insights:
            lines.append("Key insights:")
            for item in insights[:4]:
                lines.append(f"- {item}")

        suggestions = report.get("next_week_suggestions") or []
        if suggestions:
            lines.append("Next-week suggestions:")
            for item in suggestions[:4]:
                lines.append(f"- {item}")

        return "\n".join(lines)

    @mcp.tool()
    def lifeops_next_focus(date: str | None = None, now_time: str | None = None) -> str:
        """Recommend the next best task or block to focus on right now."""
        target_date = date or datetime.now().strftime("%Y-%m-%d")
        current_time = now_time or datetime.now().strftime("%H:%M")
        prefs = SettingsService().get_preferences_for_planning()
        state_service = DailyStateService()
        overrides = state_service.get_planning_overrides(target_date, prefs)
        signals = state_service.get_signals_for_date(target_date)

        tasks = TaskService().list_all(active_only=False)
        today_tasks, overdue_tasks = _select_relevant_tasks(
            tasks,
            target_date=target_date,
            include_completed=False,
        )
        active_tasks = [task for task in tasks if task.status in {"todo", "in_progress", "deferred"}]
        active_tasks.sort(key=_task_priority_key)

        events = CalendarService().list_for_date(target_date)
        current_event, next_event = _find_current_and_next_event(events, current_time)
        saved_plan = _get_latest_plan_for_date(target_date)
        current_block, next_block = _find_current_and_next_block(saved_plan, current_time)

        if current_event is not None:
            response = [
                f"Right now you are inside a fixed commitment: {current_event.title} "
                f"({current_event.start_at[11:16]}-{current_event.end_at[11:16]})."
            ]
            if next_block is not None:
                response.append(
                    "After that, the next planned block is "
                    f"{next_block.get('title', 'Unnamed block')} ({next_block.get('start', '?')}-{next_block.get('end', '?')})."
                )
            elif next_event is not None:
                response.append(
                    f"The next calendar event after this is {next_event.title} at {next_event.start_at[11:16]}."
                )
            return " ".join(response)

        chosen_task, source_label = _choose_focus_task(
            current_block=current_block,
            next_block=next_block,
            overdue_tasks=overdue_tasks,
            today_tasks=today_tasks,
            active_tasks=active_tasks,
            overrides=overrides,
            signals=signals,
        )

        if chosen_task is None:
            return "No obvious next focus task was found. Check today's brief and consider generating a fresh plan."

        reasons = []
        if source_label:
            reasons.append(source_label)
        if overdue_tasks and chosen_task.id == overdue_tasks[0].id:
            reasons.append("it is overdue")
        elif chosen_task.due_at and chosen_task.due_at[:10] == target_date:
            reasons.append("it is due today")
        if chosen_task.energy_type == "deep_work":
            reasons.append("it is a deep-work task")
        if signals and signals[0].energy_level is not None:
            reasons.append(f"latest energy={signals[0].energy_level}/5")

        response = [
            f"Recommended next focus: {chosen_task.title}.",
            f"Status: {chosen_task.status}; due={chosen_task.due_at or 'none'}; estimated={chosen_task.estimated_minutes or '?'}m.",
        ]
        if reasons:
            response.append("Why: " + ", ".join(reasons) + ".")
        if next_event is not None:
            response.append(f"Upcoming calendar constraint: {next_event.title} at {next_event.start_at[11:16]}.")
        return " ".join(response)

    @mcp.tool()
    def lifeops_review_prep(date: str | None = None) -> str:
        """Prepare an end-of-day review snapshot Hermes can use for coaching."""
        target_date = date or datetime.now().strftime("%Y-%m-%d")
        tasks = TaskService().list_all(active_only=False)
        planned_tasks, overdue_tasks = _select_relevant_tasks(
            tasks,
            target_date=target_date,
            include_completed=True,
        )
        completed_today: list[Task] = []
        completed_ids: set[str] = set()
        for task in planned_tasks:
            if task.status == "done" and task.id not in completed_ids:
                completed_today.append(task)
                completed_ids.add(task.id)

        for task in tasks:
            if (
                task.status == "done"
                and task.updated_at.startswith(target_date)
                and task.id not in completed_ids
            ):
                completed_today.append(task)
                completed_ids.add(task.id)

        pending_today = [
            task
            for task in planned_tasks
            if task.status in {"todo", "in_progress", "deferred"}
        ]

        saved_plan = _get_latest_plan_for_date(target_date)
        today_review = _get_review_for_date(target_date)

        lines = [
            f"Review prep for {target_date}",
            f"Completed today: {len(completed_today)}",
            f"Still open from today: {len(pending_today)}",
            f"Overdue still open: {len(overdue_tasks)}",
        ]

        if saved_plan is not None:
            lines.append(f"Plan summary: {saved_plan.get('summary', 'n/a')}")
            review_questions = saved_plan.get("review_questions") or []
            if review_questions:
                lines.append("Plan review questions:")
                for question in review_questions[:4]:
                    lines.append(f"- {question}")

        if completed_today:
            lines.append("Completed tasks:")
            for task in completed_today[:5]:
                lines.append(f"- {task.title} ({task.actual_minutes or '?'}m actual)")

        if pending_today:
            lines.append("Unfinished focus tasks:")
            for task in pending_today[:5]:
                lines.append(_format_task(task))

        if today_review is not None:
            lines.append(
                "An end-of-day review already exists: "
                f"completion_rate={today_review.completion_rate if today_review.completion_rate is not None else 'n/a'}, "
                f"energy={today_review.energy_level if today_review.energy_level is not None else 'n/a'}/5."
            )
        else:
            lines.append("Suggested review prompts:")
            lines.append("- What was the single biggest win today?")
            lines.append("- What made unfinished tasks stall?")
            lines.append("- Was today's plan overloaded, vague, or interrupted?")
            lines.append("- What should be changed tomorrow?")

        return "\n".join(lines)

    @mcp.tool()
    def lifeops_interrupt_recovery(
        date: str | None = None,
        now_time: str | None = None,
        available_minutes: int | None = None,
        interruption_note: str | None = None,
    ) -> str:
        """Recommend how to restart after disruption, distraction, or schedule slip."""
        target_date = date or datetime.now().strftime("%Y-%m-%d")
        current_time = now_time or datetime.now().strftime("%H:%M")
        prefs = SettingsService().get_preferences_for_planning()
        state_service = DailyStateService()
        overrides = state_service.get_planning_overrides(target_date, prefs)
        signals = state_service.get_signals_for_date(target_date)

        tasks = TaskService().list_all(active_only=False)
        today_tasks, overdue_tasks = _select_relevant_tasks(
            tasks,
            target_date=target_date,
            include_completed=False,
        )
        active_tasks = [task for task in tasks if task.status in {"todo", "in_progress", "deferred"}]
        active_tasks.sort(key=_task_priority_key)

        events = CalendarService().list_for_date(target_date)
        current_event, next_event = _find_current_and_next_event(events, current_time)
        saved_plan = _get_latest_plan_for_date(target_date)
        current_block, next_block = _find_current_and_next_block(saved_plan, current_time)

        lines = [f"Recovery plan for {target_date} at {current_time}"]
        if interruption_note:
            lines.append(f"Interruption note: {interruption_note}")

        if current_event is not None:
            lines.append(
                "Current constraint: "
                f"{current_event.title} ({current_event.start_at[11:16]}-{current_event.end_at[11:16]})."
            )
            if next_block is not None:
                lines.append(
                    "Resume target after the event: "
                    f"{next_block.get('title', 'Unnamed block')} "
                    f"({next_block.get('start', '?')}-{next_block.get('end', '?')})."
                )
            elif next_event is not None:
                lines.append(f"Next fixed event after this: {next_event.title} at {next_event.start_at[11:16]}.")
            else:
                lines.append("Use the remaining time after this event for the highest-priority unfinished task.")
            return "\n".join(lines)

        chosen_task, source_label = _choose_focus_task(
            current_block=current_block,
            next_block=next_block,
            overdue_tasks=overdue_tasks,
            today_tasks=today_tasks,
            active_tasks=active_tasks,
            overrides=overrides,
            signals=signals,
        )

        candidate_pool = _dedupe_tasks(overdue_tasks + today_tasks + active_tasks)
        if available_minutes is not None and available_minutes > 0:
            lines.append(f"Available window: about {available_minutes} minutes.")
            shorter = _pick_task_for_window(candidate_pool, available_minutes, chosen_task)
            if shorter is not None:
                chosen_task = shorter
                source_label = "it fits the recovery window without overcommitting"

        if chosen_task is None:
            lines.append("No clear restart task found. The safest next step is to regenerate or refresh today's plan.")
            return "\n".join(lines)

        lines.append(
            "Best restart target: "
            f"{chosen_task.title} [{chosen_task.status}] "
            f"(due={chosen_task.due_at or 'none'}, est={chosen_task.estimated_minutes or '?'}m)."
        )
        reasons = []
        if source_label:
            reasons.append(source_label)
        if overdue_tasks and chosen_task.id == overdue_tasks[0].id:
            reasons.append("it is currently overdue")
        elif chosen_task.due_at and chosen_task.due_at[:10] == target_date:
            reasons.append("it is due today")
        if signals and signals[0].energy_level is not None:
            reasons.append(f"latest energy={signals[0].energy_level}/5")
        if reasons:
            lines.append("Why this first: " + ", ".join(reasons) + ".")

        micro_step = _build_restart_step(chosen_task, available_minutes)
        lines.append(f"Restart step: {micro_step}")

        fallback_task = _pick_fallback_task(candidate_pool, chosen_task, available_minutes)
        if fallback_task is not None:
            lines.append(
                "Fallback if focus is still low: "
                f"{fallback_task.title} (est={fallback_task.estimated_minutes or '?'}m, energy={fallback_task.energy_type})."
            )

        deferrable_task = _pick_deferrable_task(today_tasks, chosen_task)
        if deferrable_task is not None:
            lines.append(
                "If the day is overloaded, defer this first: "
                f"{deferrable_task.title} (imp={deferrable_task.importance}, urg={deferrable_task.urgency})."
            )

        if next_event is not None:
            lines.append(f"Next hard boundary: {next_event.title} at {next_event.start_at[11:16]}.")

        return "\n".join(lines)

    @mcp.tool()
    def lifeops_tomorrow_prep(date: str | None = None) -> str:
        """Prepare tomorrow's setup so Hermes can coach the next day more effectively."""
        if date is not None:
            target_date = date
        else:
            target_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

        previous_date = (datetime.strptime(target_date, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
        settings_service = SettingsService()
        prefs = settings_service.get_preferences_for_planning()
        rules = settings_service.get_active_rules()[:5]
        state_service = DailyStateService()
        latest_state = state_service.get_signals_for_date(previous_date)

        tasks = TaskService().list_all(active_only=False)
        tomorrow_tasks, overdue_tasks = _select_relevant_tasks(
            tasks,
            target_date=target_date,
            include_completed=False,
        )
        active_tasks = [task for task in tasks if task.status in {"todo", "in_progress", "deferred"}]
        active_tasks.sort(key=_task_priority_key)

        events = CalendarService().list_for_date(target_date)
        first_event = min(events, key=lambda event: event.start_at) if events else None
        saved_plan = _get_latest_plan_for_date(target_date)
        _, first_block = _find_current_and_next_block(saved_plan, "00:00")
        chosen_task, _ = _choose_focus_task(
            current_block=None,
            next_block=first_block,
            overdue_tasks=overdue_tasks,
            today_tasks=tomorrow_tasks,
            active_tasks=active_tasks,
            overrides=prefs,
            signals=latest_state,
        )
        previous_review = _get_review_for_date(previous_date)

        lines = [
            f"Tomorrow prep for {target_date}",
            f"Wake/Sleep target: {prefs.get('wake_time')} - {prefs.get('sleep_time')}",
            f"Carryover overdue tasks: {len(overdue_tasks)}",
            f"Tasks already tied to tomorrow: {len(tomorrow_tasks)}",
        ]

        if latest_state:
            lines.append(
                "Latest known state tonight: "
                f"mood={latest_state[0].mood_label or 'n/a'}, "
                f"energy={latest_state[0].energy_level if latest_state[0].energy_level is not None else 'n/a'}/5, "
                f"stress={latest_state[0].stress_level if latest_state[0].stress_level is not None else 'n/a'}/5"
            )

        if first_event is not None:
            lines.append(
                f"First fixed event: {first_event.title} "
                f"({first_event.start_at[11:16]}-{first_event.end_at[11:16]})."
            )
        else:
            lines.append("First fixed event: none recorded.")

        if saved_plan is not None:
            lines.append(f"Saved plan already exists: {saved_plan.get('summary', 'n/a')}")
        else:
            lines.append("Saved plan status: none yet. Generate a fresh plan before sleep or first thing tomorrow.")

        if overdue_tasks:
            lines.append("Top carryover tasks:")
            for task in overdue_tasks[:3]:
                lines.append(_format_task(task))

        tomorrow_only = [task for task in tomorrow_tasks if task not in overdue_tasks]
        if tomorrow_only:
            lines.append("Top tomorrow-bound tasks:")
            for task in tomorrow_only[:3]:
                lines.append(_format_task(task))

        if chosen_task is not None:
            lines.append(
                "Suggested first meaningful task: "
                f"{chosen_task.title} (est={chosen_task.estimated_minutes or '?'}m, energy={chosen_task.energy_type})."
            )

        if first_block is not None:
            lines.append(
                "First plan block: "
                f"{first_block.get('title', 'Unnamed block')} "
                f"({first_block.get('start', '?')}-{first_block.get('end', '?')})."
            )

        risks = _build_tomorrow_risks(
            overdue_tasks=overdue_tasks,
            first_event=first_event,
            previous_review=previous_review,
            saved_plan=saved_plan,
        )
        if risks:
            lines.append("Main risks tomorrow:")
            for item in risks:
                lines.append(f"- {item}")

        setup_actions = _build_tomorrow_setup_actions(
            saved_plan=saved_plan,
            chosen_task=chosen_task,
            first_event=first_event,
            rules=rules,
        )
        if setup_actions:
            lines.append("Tonight's setup actions:")
            for item in setup_actions:
                lines.append(f"- {item}")

        return "\n".join(lines)


def _select_relevant_tasks(
    tasks: list[Task],
    *,
    target_date: str,
    include_completed: bool,
) -> tuple[list[Task], list[Task]]:
    active_statuses = {"todo", "in_progress", "deferred"}
    visible_statuses = active_statuses | {"done"} if include_completed else active_statuses

    today_tasks: list[Task] = []
    overdue_tasks: list[Task] = []
    for task in tasks:
        if task.status not in visible_statuses:
            continue

        due_date = task.due_at[:10] if task.due_at else None
        start_date = task.start_at[:10] if task.start_at else None
        if due_date == target_date or start_date == target_date:
            today_tasks.append(task)
        elif task.status in active_statuses and due_date and due_date < target_date:
            overdue_tasks.append(task)

    today_tasks.sort(key=_task_priority_key)
    overdue_tasks.sort(key=_task_priority_key)
    return today_tasks, overdue_tasks


def _task_priority_key(task: Task) -> tuple[int, str, str]:
    return (-(task.importance + task.urgency), task.due_at or "9999-99-99T99:99:99", task.title.lower())


def _format_task(task: Task) -> str:
    due = task.due_at[:16] if task.due_at else "no_due"
    est = f"{task.estimated_minutes}m" if task.estimated_minutes else "?"
    return (
        f"- {task.title} [{task.status}] "
        f"due={due} est={est} imp={task.importance} urg={task.urgency}"
    )


def _get_latest_plan_for_date(target_date: str) -> dict | None:
    with get_session() as session:
        statement = (
            select(DailyPlan)
            .where(DailyPlan.date == target_date)
            .order_by(DailyPlan.created_at.desc())  # type: ignore[attr-defined]
        )
        plan = session.exec(statement).first()

    if plan is None:
        return None

    data = json.loads(plan.plan_json) if plan.plan_json else {}
    data["plan_id"] = plan.id
    data["approved"] = plan.approved
    return data


def _find_current_and_next_event(events: list, current_time: str):
    current_event = None
    next_event = None
    sorted_events = sorted(events, key=lambda event: event.start_at)
    for event in sorted_events:
        start = event.start_at[11:16]
        end = event.end_at[11:16]
        if start <= current_time <= end:
            current_event = event
        elif start > current_time and next_event is None:
            next_event = event
    return current_event, next_event


def _find_current_and_next_block(plan: dict | None, current_time: str):
    if not plan:
        return None, None
    current_block = None
    next_block = None
    for block in plan.get("time_blocks") or []:
        start = block.get("start")
        end = block.get("end")
        if not start or not end:
            continue
        if start <= current_time <= end:
            current_block = block
        elif start > current_time and next_block is None:
            next_block = block
    return current_block, next_block


def _choose_focus_task(
    *,
    current_block: dict | None,
    next_block: dict | None,
    overdue_tasks: list[Task],
    today_tasks: list[Task],
    active_tasks: list[Task],
    overrides: dict,
    signals: list,
) -> tuple[Task | None, str | None]:
    if current_block is not None:
        block_task = _task_from_plan_block(current_block, today_tasks + overdue_tasks + active_tasks)
        if block_task is not None:
            return block_task, "it matches the current plan block"

    if next_block is not None:
        block_task = _task_from_plan_block(next_block, today_tasks + overdue_tasks + active_tasks)
        if block_task is not None:
            return block_task, "it matches the next plan block"

    energy_level = signals[0].energy_level if signals and signals[0].energy_level is not None else None
    max_deep_work = overrides.get("max_deep_work_blocks")
    allow_deep_work = not (
        (energy_level is not None and energy_level <= 2)
        or (isinstance(max_deep_work, int) and max_deep_work <= 0)
    )

    preferred_pool = overdue_tasks + [task for task in today_tasks if task not in overdue_tasks]
    if not preferred_pool:
        preferred_pool = active_tasks

    if not allow_deep_work:
        lighter = [task for task in preferred_pool if task.energy_type != "deep_work"]
        if lighter:
            return lighter[0], "current state suggests lighter work first"

    return (preferred_pool[0], "it is the highest-priority active task") if preferred_pool else (None, None)


def _dedupe_tasks(tasks: list[Task]) -> list[Task]:
    seen: set[str] = set()
    result: list[Task] = []
    for task in tasks:
        if task.id in seen:
            continue
        seen.add(task.id)
        result.append(task)
    return result


def _pick_task_for_window(
    tasks: list[Task],
    available_minutes: int,
    preferred: Task | None,
) -> Task | None:
    if preferred is not None and preferred.estimated_minutes and preferred.estimated_minutes <= available_minutes:
        return preferred

    fitting = [
        task
        for task in tasks
        if task.estimated_minutes is not None and task.estimated_minutes <= available_minutes
    ]
    if fitting:
        fitting.sort(key=_task_priority_key)
        return fitting[0]

    return preferred


def _pick_fallback_task(tasks: list[Task], chosen_task: Task, available_minutes: int | None) -> Task | None:
    for task in tasks:
        if task.id == chosen_task.id:
            continue
        if task.energy_type == "deep_work":
            continue
        if available_minutes is not None and task.estimated_minutes and task.estimated_minutes > available_minutes:
            continue
        return task
    return None


def _pick_deferrable_task(today_tasks: list[Task], chosen_task: Task) -> Task | None:
    candidates = [
        task
        for task in today_tasks
        if task.id != chosen_task.id and task.status in {"todo", "in_progress", "deferred"}
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda task: (task.importance + task.urgency, task.due_at or "9999-99-99T99:99:99", task.title.lower()))
    return candidates[0]


def _build_restart_step(task: Task, available_minutes: int | None) -> str:
    if available_minutes is not None and available_minutes <= 20:
        return (
            f"Open or prepare {task.title}, spend 3 minutes defining the exact next sub-step, "
            "then do one short focused sprint."
        )
    if task.estimated_minutes and task.estimated_minutes >= 90:
        return f"Break {task.title} into one 25-minute restart sprint and stop after the first concrete checkpoint."
    return f"Start {task.title} with a single focused block and stop only after a concrete visible checkpoint."


def _build_tomorrow_risks(
    *,
    overdue_tasks: list[Task],
    first_event,
    previous_review: DailyReview | None,
    saved_plan: dict | None,
) -> list[str]:
    risks: list[str] = []
    if len(overdue_tasks) >= 3:
        risks.append("carryover load is already high, so tomorrow can turn into reactive cleanup if priorities are not narrowed")
    if first_event is not None and first_event.start_at[11:16] <= "09:00":
        risks.append("the first fixed event is early, which reduces setup time before the day starts")
    if previous_review is None:
        risks.append("there is no end-of-day review for today, so tomorrow may repeat the same planning mistakes")
    if saved_plan is None:
        risks.append("tomorrow still has no saved plan, so Hermes will be guessing unless you generate one")
    return risks


def _build_tomorrow_setup_actions(
    *,
    saved_plan: dict | None,
    chosen_task: Task | None,
    first_event,
    rules: list[str],
) -> list[str]:
    actions: list[str] = []
    if saved_plan is None:
        actions.append("Run plans_generate for tomorrow before sleep or immediately after waking up.")
    if chosen_task is not None:
        actions.append(f"Prepare the materials or context for {chosen_task.title} tonight so the first block has low startup friction.")
    if first_event is not None:
        actions.append(f"Pre-pack anything needed for {first_event.title} so the morning is not spent searching or switching.")
    if rules:
        actions.append(f"Keep this rule in mind first: {rules[0]}")
    return actions


def _task_from_plan_block(block: dict, tasks: list[Task]) -> Task | None:
    task_id = block.get("task_id")
    if task_id:
        for task in tasks:
            if task.id == task_id:
                return task

    title = (block.get("title") or "").strip().lower()
    if not title:
        return None
    for task in tasks:
        if task.title.lower() == title:
            return task
    for task in tasks:
        if title in task.title.lower():
            return task
    return None


def _get_review_for_date(target_date: str) -> DailyReview | None:
    with get_session() as session:
        statement = select(DailyReview).where(DailyReview.date == target_date)
        return session.exec(statement).first()
