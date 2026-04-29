"""MCP tools for LifeOps goal tracking."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from backend.app.services.goal_service import get_goal_service


def register(mcp: FastMCP) -> None:
    """Register goal tools."""

    @mcp.tool()
    def goals_summary() -> str:
        """Return the active goal progress summary."""
        summary = get_goal_service().get_goals_summary()
        if not summary:
            return "No active goals found."
        return f"Goal summary:\n{summary}"

    @mcp.tool()
    def goals_update_progress(title_keyword: str, progress_pct: int) -> str:
        """Update goal progress by matching a title keyword."""
        service = get_goal_service()
        goals = service.get_active_goals()
        matches = [
            goal
            for goal in goals
            if title_keyword.strip().lower() in goal["title"].lower()
        ]

        if not matches:
            return f'No goal containing "{title_keyword}" was found.'
        if len(matches) > 1:
            titles = ", ".join(goal["title"] for goal in matches[:3])
            return (
                f'Found {len(matches)} matching goals: {titles}. '
                "Please use a more specific keyword."
            )

        goal = matches[0]
        updated = service.update_progress(goal["id"], progress_pct)
        if updated is None:
            return f'Failed to update goal "{goal["title"]}".'
        return f'Updated goal "{updated["title"]}" to {updated["progress"]}% progress.'
