"""MCP tools for LifeOps memory retrieval."""

from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP


def register(mcp: FastMCP) -> None:
    """Register memory retrieval tools."""

    @mcp.tool()
    def memory_user_profile() -> str:
        """获取用户完整画像（静态身份 + 偏好 + 课表 + 个性）。"""
        from backend.app.config import settings

        profile_lines = [
            "## 用户画像",
            f"姓名: {settings.user_display_name}",
            f"时区: {settings.default_timezone}",
        ]

        # Load user_profile.py if exists
        try:
            from backend.app.prompts.user_profile import USER_PROFILE
            profile_lines.append(f"\n{USER_PROFILE}")
        except ImportError:
            profile_lines.append("(user_profile.py 未找到)")

        return "\n".join(profile_lines)

    @mcp.tool()
    def memory_user_model(window_days: int = 7) -> str:
        """获取最近 N 天的动态用户模型（完成率、估时偏差、精力模式、失败原因等统计数据）。

        Args:
            window_days: 统计窗口天数，默认 7
        """
        from backend.app.services.memory_service import get_memory_service

        service = get_memory_service()
        model = service.get_user_model(window_days=window_days)
        prompt_block = service.to_prompt_block(model)

        if not prompt_block:
            return f"最近 {window_days} 天数据不足，无法生成用户模型。"
        return prompt_block

    @mcp.tool()
    def memory_recent_reflections(limit: int = 5) -> str:
        """获取最近的追问反馈记录（用户在任务结束后的真实感受和体验）。

        Args:
            limit: 返回数量，默认 5 条
        """
        from sqlmodel import Session, select
        from backend.app.database import get_engine
        from backend.app.models.review import AutoReflection

        with Session(get_engine()) as session:
            stmt = (
                select(AutoReflection)
                .order_by(AutoReflection.created_at.desc())
                .limit(min(limit, 20))
            )
            reflections = session.exec(stmt).all()

        if not reflections:
            return "还没有追问反馈记录。"

        lines = []
        for r in reflections:
            date_str = r.created_at[:10] if r.created_at else "?"
            lines.append(f"• [{date_str}] {r.question} → {r.answer}")
        return f"最近 {len(reflections)} 条反馈:\n" + "\n".join(lines)
