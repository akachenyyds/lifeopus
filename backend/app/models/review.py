"""Database models for reviews."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class DailyReview(SQLModel, table=True):
    """A nightly review record."""

    __tablename__ = "daily_reviews"

    id: str = Field(primary_key=True)
    date: str  # YYYY-MM-DD
    plan_id: Optional[str] = Field(default=None, foreign_key="daily_plans.id")
    completion_rate: Optional[float] = Field(default=None)  # 0.0 - 1.0
    energy_level: Optional[int] = Field(default=None)  # 1-5
    main_failure_reason: Optional[str] = Field(default=None)
    review_text: Optional[str] = Field(default=None)  # Free-form user notes
    extracted_lessons_json: Optional[str] = Field(default=None)  # Agent-extracted lessons
    adjustment_suggestions: Optional[str] = Field(default=None)  # For next day
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
