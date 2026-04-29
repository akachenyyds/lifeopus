"""MCP tools for LifeOps goal tracking."""

from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP


def register(mcp: FastMCP) -> None:
    """Register goal tools."""

    @mcp.tool()
    def goals_summary() -> str:
        """获取所有活跃目标的进度摘要。"""
        from backend.app.services.goal_service import get_goal_service

        summary = get_goal_service().get_goals_summary()
        if not summary:
            return "目前没有设定的目标。"
        return f"目标进度:\n{summary}"

    @mcp.tool()
    def goals_update_progress(title_keyword: str, progress_pct: int) -> str:
        """更新目标进度百分比。

        Args:
            title_keyword: 目标标题关键词
            progress_pct: 新的进度百分比 (0-100)
        """
        from backend.app.services.goal_service import get_goal_service

        service = get_goal_service()
        goals = service.list_goals()

        matched = [g for g in goals if title_keyword in g.title]
        if not matched:
            return f"找不到包含「{title_keyword}」的目标。"
        if len(matched) > 1:
            titles = ", ".join(f"「{g.title}」" for g in matched)
            return f"匹配到多个目标: {titles}。请用更精确的关键词。"

        goal = matched[0]
        service.update_goal_progress(goal.id, progress_pct)
        return f"已更新「{goal.title}」进度为 {progress_pct}%。"
