"""Database model for mood and state signals that influence planning."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class DailyStateSignal(SQLModel, table=True):
    """A lightweight daily state signal captured from inbound messages."""

    __tablename__ = "daily_state_signals"

    id: str = Field(primary_key=True)
    date: str
    source: str = Field(default="telegram")
    mood_label: Optional[str] = Field(default=None)
    energy_level: Optional[int] = Field(default=None)
    stress_level: Optional[int] = Field(default=None)
    raw_text: str = Field(default="")
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
