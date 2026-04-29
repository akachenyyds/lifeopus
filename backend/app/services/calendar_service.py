"""Calendar service — CRUD operations backed by SQLite."""

import uuid
from datetime import datetime

from sqlmodel import Session, select

from backend.app.database import get_session
from backend.app.models.calendar_event import CalendarEvent
from backend.app.schemas.calendar_schema import CalendarEventCreate


class CalendarService:
    """Manages calendar event persistence and queries."""

    def create(self, event_in: CalendarEventCreate, external_id: str | None = None) -> CalendarEvent:
        """Create a new calendar event."""
        event = CalendarEvent(
            id=f"event_{uuid.uuid4().hex[:8]}",
            source=event_in.source,
            external_id=external_id,
            title=event_in.title,
            start_at=event_in.start_at,
            end_at=event_in.end_at,
            location=event_in.location,
            event_type=event_in.event_type.value,
            movable=event_in.movable,
        )
        with get_session() as session:
            session.add(event)
            session.commit()
            session.refresh(event)
        return event

    def get(self, event_id: str) -> CalendarEvent | None:
        """Get an event by ID."""
        with get_session() as session:
            return session.get(CalendarEvent, event_id)

    def list_for_date(self, date: str) -> list[CalendarEvent]:
        """List events for a specific date (YYYY-MM-DD).

        Catches cross-midnight events: start OR end falls on this date.
        """
        day_start = f"{date}T00:00:00"
        day_end = f"{date}T23:59:59"

        with get_session() as session:
            # Events that START on this date OR END on this date (cross-midnight)
            from sqlalchemy import or_, and_
            query = select(CalendarEvent).where(
                or_(
                    # Normal: starts on this date
                    and_(
                        CalendarEvent.start_at >= day_start,
                        CalendarEvent.start_at <= day_end,
                    ),
                    # Cross-midnight: started yesterday but ends today
                    and_(
                        CalendarEvent.start_at < day_start,
                        CalendarEvent.end_at > day_start,
                        CalendarEvent.end_at <= day_end,
                    ),
                )
            )
            return list(session.exec(query).all())

    def list_range(self, start_date: str, end_date: str) -> list[CalendarEvent]:
        """List events within a date range (inclusive both ends).

        Returns events that occupy any time in [start_date 00:00, end_date 23:59]:
        - Events whose start_at falls in the range, OR
        - Events that started before the range but end within it (cross-midnight).
        """
        range_start = f"{start_date}T00:00:00"
        range_end = f"{end_date}T23:59:59"

        with get_session() as session:
            from sqlalchemy import or_, and_
            query = select(CalendarEvent).where(
                or_(
                    # Normal: starts within range
                    and_(
                        CalendarEvent.start_at >= range_start,
                        CalendarEvent.start_at <= range_end,
                    ),
                    # Cross-midnight: started before range but ends within it
                    and_(
                        CalendarEvent.start_at < range_start,
                        CalendarEvent.end_at > range_start,
                    ),
                )
            )
            return list(session.exec(query).all())

    def list_all(self) -> list[CalendarEvent]:
        """List all calendar events."""
        with get_session() as session:
            return list(session.exec(select(CalendarEvent)).all())

    def delete(self, event_id: str) -> bool:
        """Delete an event by ID."""
        with get_session() as session:
            event = session.get(CalendarEvent, event_id)
            if not event:
                return False
            session.delete(event)
            session.commit()
        return True

    def get_events_as_dicts(self, date: str) -> list[dict]:
        """Get events as normalized dicts for the planning engine."""
        events = self.list_for_date(date)
        return [
            {
                "id": e.id,
                "source": e.source,
                "title": e.title,
                "start_at": e.start_at,
                "end_at": e.end_at,
                "location": e.location,
                "event_type": e.event_type,
                "movable": e.movable,
            }
            for e in events
        ]

    def find_by_external_id(self, external_id: str) -> CalendarEvent | None:
        """Find an event by its external_id (used for ICS import dedup)."""
        with get_session() as session:
            query = select(CalendarEvent).where(
                CalendarEvent.external_id == external_id
            )
            return session.exec(query).first()
