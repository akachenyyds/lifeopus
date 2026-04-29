"""MCP tools for LifeOps calendar management."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from mcp.server.fastmcp import FastMCP

from backend.app.schemas.calendar_schema import CalendarEventCreate
from backend.app.services.calendar_service import CalendarService


def register(mcp: FastMCP) -> None:
    """Register calendar tools."""

    @mcp.tool()
    def calendar_list(start_date: str, end_date: str) -> str:
        """List calendar events in a date range."""
        events = CalendarService().list_range(start_date, end_date)
        if not events:
            return f"No calendar events found between {start_date} and {end_date}."

        lines = []
        for event in events:
            parts = [f"{event.start_at} -> {event.end_at}", event.title]
            if event.location:
                parts.append(f"location={event.location}")
            parts.append(f"type={event.event_type}")
            lines.append(" | ".join(parts))
        return f"Found {len(events)} calendar event(s):\n" + "\n".join(lines)

    @mcp.tool()
    def calendar_create(
        title: str,
        start_at: str,
        end_at: Optional[str] = None,
        location: Optional[str] = None,
        event_type: str = "other",
    ) -> str:
        """Create a calendar event."""
        try:
            resolved_end_at = end_at or _default_end_time(start_at)
            event_in = CalendarEventCreate(
                title=title,
                start_at=start_at,
                end_at=resolved_end_at,
                location=location,
                event_type=_normalize_event_type(event_type),
            )
        except Exception as exc:
            return f"Failed to validate calendar event: {exc}"

        event = CalendarService().create(event_in)
        return (
            f'Created calendar event "{event.title}" (ID: {event.id}) '
            f"from {event.start_at} to {event.end_at}."
        )


def _default_end_time(start_at: str) -> str:
    start = datetime.fromisoformat(start_at)
    return (start + timedelta(hours=1)).isoformat(timespec="seconds")


def _normalize_event_type(event_type: str) -> str:
    normalized = event_type.strip().lower()
    aliases = {
        "study": "class",
        "course": "class",
        "lecture": "class",
        "workout": "exercise",
        "gym": "exercise",
        "food": "meal",
    }
    return aliases.get(normalized, normalized)
