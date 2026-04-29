"""Database models for daily plans and plan blocks."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class DailyPlan(SQLModel, table=True):
    """A generated daily plan stored in the database."""

    __tablename__ = "daily_plans"

    id: str = Field(primary_key=True)
    date: str  # YYYY-MM-DD
    pressure_level: Optional[str] = Field(default=None)  # low | medium | high | extreme
    strategy: Optional[str] = Field(default=None)
    summary: Optional[str] = Field(default=None)
    main_risk: Optional[str] = Field(default=None)
    raw_input_json: Optional[str] = Field(default=None)  # Full input snapshot
    plan_json: Optional[str] = Field(default=None)  # Full plan output
    approved: bool = Field(default=False)
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat())


class PlanBlock(SQLModel, table=True):
    """A time block within a daily plan."""

    __tablename__ = "plan_blocks"

    id: str = Field(primary_key=True)
    plan_id: str = Field(foreign_key="daily_plans.id")
    start_at: str  # HH:MM or ISO 8601
    end_at: str
    title: str
    block_type: str = Field(default="task")  # deep_work | light_task | break | review | buffer
    task_id: Optional[str] = Field(default=None)
    goal: Optional[str] = Field(default=None)
    fallback: Optional[str] = Field(default=None)
    completed: Optional[bool] = Field(default=None)
    actual_minutes: Optional[int] = Field(default=None)
