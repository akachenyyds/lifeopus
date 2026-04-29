"""MCP tools for LifeOps daily planning."""

from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP


def register(mcp: FastMCP) -> None:
    """Register planning tools."""

    @mcp.tool()
    def plans_generate(date: str) -> str:
        """生成指定日期的日计划。调用 LifeOps 规划引擎，综合课表、任务、精力和历史完成率。

        Args:
            date: 目标日期 (YYYY-MM-DD)
        """
        from backend.app.services.planning_service import PlanningService

        plan = PlanningService().generate_plan(date)
        if not plan:
            return f"无法为 {date} 生成日计划。"

        lines = [f"📋 {date} 日计划"]
        if hasattr(plan, "time_blocks") and plan.time_blocks:
            for block in plan.time_blocks:
                time_str = block.get("start", "?")
                title = block.get("title", block.get("task", "?"))
                lines.append(f"  {time_str} — {title}")
        if hasattr(plan, "raw_text") and plan.raw_text:
            lines.append(plan.raw_text[:500])
        elif hasattr(plan, "plan_text") and plan.plan_text:
            lines.append(plan.plan_text[:500])
        return "\n".join(lines)

    @mcp.tool()
    def plans_get(date: str) -> str:
        """获取已生成的日计划。如果还没有生成，返回空。

        Args:
            date: 日期 (YYYY-MM-DD)
        """
        from backend.app.services.planning_service import PlanningService

        plan = PlanningService().get_plan(date)
        if not plan:
            return f"{date} 还没有生成日计划。可以用 plans_generate 工具生成。"

        lines = [f"📋 {date} 日计划 (已存在)"]
        if hasattr(plan, "time_blocks") and plan.time_blocks:
            for block in plan.time_blocks:
                time_str = block.get("start", "?")
                title = block.get("title", block.get("task", "?"))
                lines.append(f"  {time_str} — {title}")
        if hasattr(plan, "raw_text") and plan.raw_text:
            lines.append(plan.raw_text[:500])
        elif hasattr(plan, "plan_text") and plan.plan_text:
            lines.append(plan.plan_text[:500])
        return "\n".join(lines)
