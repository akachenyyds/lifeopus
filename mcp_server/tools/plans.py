"""MCP tools for LifeOps daily planning."""

from __future__ import annotations

import json
import uuid

from mcp.server.fastmcp import FastMCP
from sqlmodel import select

from backend.app.agents.daily_planner_agent import DailyPlannerAgent
from backend.app.connectors.db_calendar_connector import DbCalendarConnector
from backend.app.connectors.db_task_connector import DbTaskConnector
from backend.app.database import get_session
from backend.app.llm.provider_factory import get_llm_provider
from backend.app.models.daily_plan import DailyPlan
from backend.app.services.daily_state_service import DailyStateService
from backend.app.services.review_service import ReviewService
from backend.app.services.settings_service import SettingsService


def register(mcp: FastMCP) -> None:
    """Register planning tools."""

    @mcp.tool()
    def plans_generate(date: str) -> str:
        """Generate and persist a daily plan for the given date."""
        settings_service = SettingsService()
        user_preferences = settings_service.get_preferences_for_planning()
        planning_rules = settings_service.get_active_rules()

        state_overrides = DailyStateService().get_planning_overrides(date, user_preferences)
        if state_overrides:
            user_preferences.update(state_overrides)
            state_note = state_overrides.get("daily_state_note")
            if state_note:
                planning_rules = list(planning_rules) + [f"Daily state note: {state_note}"]

        yesterday_review = ReviewService().get_yesterday_review(date)
        agent = DailyPlannerAgent(
            task_connector=DbTaskConnector(),
            calendar_connector=DbCalendarConnector(),
            llm_provider=get_llm_provider(),
        )
        plan_output = agent.run(
            {
                "date": date,
                "user_preferences": user_preferences,
                "planning_rules": planning_rules,
                "yesterday_review": yesterday_review,
            }
        )

        plan_id = f"plan_{uuid.uuid4().hex[:8]}"
        record = DailyPlan(
            id=plan_id,
            date=date,
            pressure_level=plan_output.get("pressure_level"),
            strategy=plan_output.get("strategy"),
            summary=plan_output.get("summary"),
            main_risk=plan_output.get("main_risk"),
            plan_json=json.dumps(plan_output, ensure_ascii=False),
            approved=False,
        )
        with get_session() as session:
            session.add(record)
            session.commit()

        return _format_plan(plan_output, plan_id=plan_id, saved=True)

    @mcp.tool()
    def plans_get(date: str) -> str:
        """Get the latest saved daily plan for a date."""
        with get_session() as session:
            statement = (
                select(DailyPlan)
                .where(DailyPlan.date == date)
                .order_by(DailyPlan.created_at.desc())  # type: ignore[attr-defined]
            )
            plan = session.exec(statement).first()

        if plan is None:
            return f"No saved plan found for {date}. Run plans_generate first."

        plan_output = json.loads(plan.plan_json) if plan.plan_json else {}
        return _format_plan(plan_output, plan_id=plan.id, saved=True, approved=plan.approved)


def _format_plan(
    plan_output: dict,
    *,
    plan_id: str,
    saved: bool,
    approved: bool = False,
) -> str:
    date = plan_output.get("date", "unknown")
    pressure = plan_output.get("pressure_level", "unknown")
    summary = plan_output.get("summary") or "No summary."
    strategy = plan_output.get("strategy") or "No strategy."

    lines = [
        f"Plan ID: {plan_id}",
        f"Date: {date}",
        f"Pressure: {pressure}",
        f"Approved: {approved}",
        f"Saved: {saved}",
        f"Summary: {summary}",
        f"Strategy: {strategy}",
    ]

    top_3 = plan_output.get("top_3") or []
    if top_3:
        lines.append("Top tasks:")
        for item in top_3[:3]:
            title = item.get("title", "Untitled task")
            minutes = item.get("estimated_minutes")
            reason = item.get("reason")
            task_line = f"- {title}"
            if minutes:
                task_line += f" ({minutes}m)"
            if reason:
                task_line += f" | {reason}"
            lines.append(task_line)

    time_blocks = plan_output.get("time_blocks") or []
    if time_blocks:
        lines.append("Time blocks:")
        for block in time_blocks[:6]:
            start_at = block.get("start_at") or block.get("start") or "?"
            end_at = block.get("end_at") or block.get("end") or "?"
            title = block.get("title") or block.get("task") or "Untitled block"
            lines.append(f"- {start_at}-{end_at} {title}")

    return "\n".join(lines)
