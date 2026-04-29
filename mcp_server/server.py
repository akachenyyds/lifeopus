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
        "LifeOps manages tasks, calendar events, plans, reviews, goals, and long-term "
        "personal context. Use these tools to read and update the user's personal "
        "operating system. Assume the default timezone is Asia/Shanghai unless a tool "
        "call says otherwise."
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
