"""Database model for proactive Telegram follow-up prompts and replies."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class AutoReflection(SQLModel, table=True):
    """Tracks autonomous post-event check-ins sent to the user."""

    __tablename__ = "auto_reflections"

    id: str = Field(primary_key=True)
    source_type: str  # task | calendar_event
    source_id: str
    source_title: str
    telegram_user_id: str
    scheduled_for: str  # ISO 8601 end time for the specific occurrence
    prompt_text: str
    sent_at: Optional[str] = Field(default=None)
    answered_at: Optional[str] = Field(default=None)
    response_text: Optional[str] = Field(default=None)
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
