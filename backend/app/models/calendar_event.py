"""Database models for calendar events."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class CalendarEvent(SQLModel, table=True):
    """A calendar event from any source, normalized to internal schema."""

    __tablename__ = "calendar_events"

    id: str = Field(primary_key=True)
    source: str = Field(default="manual")  # manual | google | ics | apple
    external_id: Optional[str] = Field(default=None)
    title: str
    start_at: str  # ISO 8601
    end_at: str  # ISO 8601
    location: Optional[str] = Field(default=None)
    event_type: str = Field(default="other")  # class | exam | meeting | commute | meal | other
    movable: bool = Field(default=False)
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat())
