"""LifeOps MCP Server — exposes LifeOps capabilities as MCP tools.

Run with:
    python -m mcp_server.server          # stdio mode (for Hermes)
    python -m mcp_server.server --http   # HTTP mode (for remote)
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is on sys.path so "backend.*" imports work
_project_root = str(Path(__file__).resolve().parent.parent)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "lifeops",
    instructions=(
        "LifeOps 是一个个人操作系统，管理任务、日历、日计划、复盘、目标和长期记忆。"
        "通过这些工具，你可以读写用户的个人系统数据。"
        "所有时间默认为 Asia/Shanghai (UTC+8)。"
    ),
)

# Import tool modules — each registers tools via @mcp.tool()
from mcp_server.tools.tasks import register as _reg_tasks
from mcp_server.tools.calendar import register as _reg_calendar
from mcp_server.tools.plans import register as _reg_plans
from mcp_server.tools.reviews import register as _reg_reviews
from mcp_server.tools.goals import register as _reg_goals
from mcp_server.tools.memory import register as _reg_memory

_reg_tasks(mcp)
_reg_calendar(mcp)
_reg_plans(mcp)
_reg_reviews(mcp)
_reg_goals(mcp)
_reg_memory(mcp)


def main():
    """Entry point for `python -m mcp_server.server`."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
