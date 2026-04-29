"""LifeOps MCP Server.

Run with:
    python -m mcp_server.server

The server currently exposes the project through stdio, which is the transport
Hermes uses for local MCP integrations.
"""

from __future__ import annotations

import sys
from pathlib import Path

_project_root = str(Path(__file__).resolve().parent.parent)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from mcp.server.fastmcp import FastMCP

from backend.app.database import init_db
from backend.app.services.goal_service import get_goal_service
from backend.app.services.settings_service import SettingsService


def _bootstrap_runtime() -> None:
    """Prepare the local database and seed defaults for standalone MCP use."""
    init_db()
    SettingsService().seed_defaults()
    get_goal_service().seed_initial_goals()


_bootstrap_runtime()


mcp = FastMCP(
    "lifeops",
    instructions=(
        "LifeOps is the source of truth for the user's personal operating system: tasks, "
        "calendar events, daily plans, daily reviews, goals, and structured personal "
        "context. Use LifeOps whenever the user asks what to do, how to plan the day, "
        "how to recover after losing focus, how to prepare for tomorrow, how to review "
        "the day, or when you need to create/update/complete/defer personal work items. "
        "Prefer reading LifeOps before giving planning advice, and prefer writing back to "
        "LifeOps when the user has made a decision or completed a step. Treat LifeOps "
        "data as more authoritative than generic productivity heuristics. "
        "Tool routing guide: use lifeops_today_brief for a daily snapshot; "
        "lifeops_next_focus for 'what should I do now'; lifeops_interrupt_recovery for "
        "lost-momentum or disruption recovery; lifeops_tomorrow_prep for evening or "
        "next-day setup; lifeops_review_prep before end-of-day reflection; "
        "lifeops_record_state when the user reports mood, energy, stress, fatigue, or "
        "mental friction; plans_generate and plans_get for structured day planning; "
        "tasks_* for task CRUD and execution tracking; calendar_* for fixed commitments; "
        "reviews_* for formal daily review; goals_* for long-horizon alignment; "
        "memory_* for stable profile and behavioral patterns. Ask clarifying questions "
        "only if LifeOps data and the user's request still leave multiple materially "
        "different choices unresolved. Assume the default timezone is Asia/Shanghai unless "
        "a tool call says otherwise."
    ),
)

from mcp_server.tools.calendar import register as _reg_calendar
from mcp_server.tools.goals import register as _reg_goals
from mcp_server.tools.memory import register as _reg_memory
from mcp_server.tools.personal import register as _reg_personal
from mcp_server.tools.plans import register as _reg_plans
from mcp_server.tools.reviews import register as _reg_reviews
from mcp_server.tools.tasks import register as _reg_tasks

_reg_tasks(mcp)
_reg_calendar(mcp)
_reg_plans(mcp)
_reg_reviews(mcp)
_reg_goals(mcp)
_reg_memory(mcp)
_reg_personal(mcp)


def main() -> None:
    """Entry point for `python -m mcp_server.server`."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
