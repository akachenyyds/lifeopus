"""MCP tools for LifeOps calendar management."""

from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP
from sqlmodel import Session, select

from backend.app.database import get_engine
from backend.app.models.calendar_event import CalendarEvent


def register(mcp: FastMCP) -> None:
    """Register calendar tools."""

    @mcp.tool()
    def calendar_list(start_date: str, end_date: str) -> str:
        """查询日历事件。

        Args:
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
        """
        with Session(get_engine()) as session:
            stmt = (
                select(CalendarEvent)
                .where(
                    CalendarEvent.start_at >= f"{start_date}T00:00:00",
                    CalendarEvent.start_at <= f"{end_date}T23:59:59",
                )
                .order_by(CalendarEvent.start_at)
            )
            events = session.exec(stmt).all()

        if not events:
            return f"{start_date} 到 {end_date} 没有日历事件。"

        lines = []
        for e in events:
            time_str = e.start_at[11:16] if e.start_at and len(e.start_at) > 11 else "全天"
            end_str = f"-{e.end_at[11:16]}" if e.end_at and len(e.end_at) > 11 else ""
            parts = [f"• {time_str}{end_str} {e.title}"]
            if e.location:
                parts.append(f"📍{e.location}")
            if e.event_type:
                parts.append(f"[{e.event_type}]")
            lines.append(" ".join(parts))
        return f"{start_date} 到 {end_date} 共 {len(events)} 个事件:\n" + "\n".join(lines)

    @mcp.tool()
    def calendar_create(
        title: str,
        start_at: str,
        end_at: Optional[str] = None,
        location: Optional[str] = None,
        event_type: str = "personal",
    ) -> str:
        """创建日历事件。

        Args:
            title: 事件标题
            start_at: 开始时间 (ISO 8601)
            end_at: 结束时间 (ISO 8601)
            location: 地点
            event_type: 类型 (class/personal/fixed)
        """
        from backend.app.services.calendar_service import CalendarService
        from backend.app.schemas.calendar_schema import CalendarEventCreate

        event = CalendarService().create_event(CalendarEventCreate(
            title=title,
            start_at=start_at,
            end_at=end_at,
            location=location,
            event_type=event_type,
        ))
        return f"已创建日历事件「{event.title}」({start_at[:16]})"
