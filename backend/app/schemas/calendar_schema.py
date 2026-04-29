"""Pydantic schemas for Calendar Event operations."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, model_validator


class EventType(str, Enum):
    CLASS = "class"
    EXAM = "exam"
    MEETING = "meeting"
    COMMUTE = "commute"
    MEAL = "meal"
    EXERCISE = "exercise"
    OTHER = "other"


class CalendarEventCreate(BaseModel):
    """Schema for creating a calendar event."""

    title: str
    start_at: str  # ISO 8601
    end_at: str  # ISO 8601
    location: Optional[str] = None
    event_type: EventType = EventType.OTHER
    movable: bool = False
    source: str = "manual"

    @model_validator(mode="after")
    def validate_time_range(self):
        """Require events to end after they start."""
        start_at = datetime.fromisoformat(self.start_at)
        end_at = datetime.fromisoformat(self.end_at)
        if end_at <= start_at:
            raise ValueError("end_at must be after start_at")
        return self


class CalendarEventRead(BaseModel):
    """Schema for reading a calendar event."""

    id: str
    source: str
    external_id: Optional[str] = None
    title: str
    start_at: str
    end_at: str
    location: Optional[str] = None
    event_type: EventType
    movable: bool
    created_at: str
    updated_at: str
