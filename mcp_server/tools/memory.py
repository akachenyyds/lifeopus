"""MCP tools for LifeOps memory retrieval."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from sqlmodel import Session, select

from backend.app.config import settings
from backend.app.data.user_profile import (
    USER_PROFILE,
    get_operating_system_prompt,
    get_profile_summary,
)
from backend.app.database import get_engine
from backend.app.models.auto_reflection import AutoReflection
from backend.app.services.memory_service import get_memory_service


def register(mcp: FastMCP) -> None:
    """Register memory retrieval tools."""

    @mcp.tool()
    def memory_user_profile() -> str:
        """Return the user's static profile and planning rules."""
        name = USER_PROFILE.get("name", "Unknown user")
        lines = [
            f"Name: {name}",
            f"Timezone: {settings.timezone}",
            "",
            get_profile_summary(),
            "",
            get_operating_system_prompt(),
        ]
        return "\n".join(lines)

    @mcp.tool()
    def memory_user_model(window_days: int = 7) -> str:
        """Return the recent data-driven user model."""
        model = get_memory_service().get_user_model(window_days=window_days)
        prompt_block = model.to_prompt_block()
        if not prompt_block.strip():
            return f"Not enough data to build a {window_days}-day user model."
        return prompt_block

    @mcp.tool()
    def memory_recent_reflections(limit: int = 5) -> str:
        """Return recent answered follow-up reflections."""
        with Session(get_engine()) as session:
            statement = (
                select(AutoReflection)
                .where(AutoReflection.answered_at.is_not(None))
                .order_by(AutoReflection.created_at.desc())
                .limit(max(1, min(limit, 20)))
            )
            reflections = session.exec(statement).all()

        if not reflections:
            return "No answered follow-up reflections yet."

        lines = []
        for item in reflections:
            date_str = item.answered_at[:10] if item.answered_at else item.created_at[:10]
            answer = item.response_text or "(no response text)"
            lines.append(f"[{date_str}] {item.source_title}: {answer}")
        return f"Recent reflections ({len(reflections)}):\n" + "\n".join(lines)
