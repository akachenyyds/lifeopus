"""Database models for tasks."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class Task(SQLModel, table=True):
    """A task from any source, normalized to internal schema."""

    __tablename__ = "tasks"

    id: str = Field(primary_key=True)
    source: str = Field(default="manual")  # manual | dida | github | email
    external_id: Optional[str] = Field(default=None)
    title: str
    description: Optional[str] = Field(default=None)
    project: Optional[str] = Field(default=None)
    tags: Optional[str] = Field(default=None)  # JSON array stored as string
    status: str = Field(default="todo")  # todo | in_progress | done | cancelled | deferred
    priority: Optional[int] = Field(default=None)  # Computed from importance + urgency
    importance: int = Field(default=3)  # 1-5
    urgency: int = Field(default=3)  # 1-5
    start_at: Optional[str] = Field(default=None)  # ISO 8601 start time for scheduled blocks
    due_at: Optional[str] = Field(default=None)  # ISO 8601
    time_zone: Optional[str] = Field(default=None)
    repeat_flag: Optional[str] = Field(default=None)  # RRULE string used by Dida/TickTick
    estimated_minutes: Optional[int] = Field(default=None)
    actual_minutes: Optional[int] = Field(default=None)
    energy_type: str = Field(default="normal")  # deep_work | normal | light | mindless
    difficulty: int = Field(default=3)  # 1-5
    movable: bool = Field(default=True)
    defer_count: int = Field(default=0)  # Times this task has been deferred
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat())
