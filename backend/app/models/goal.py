"""Goal model — semester/weekly/daily goals.

Goals drive the planning engine. Each goal can have sub-goals
and linked tasks. Progress auto-updates when tasks complete.
"""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class Goal(SQLModel, table=True):
    """A structured goal with progress tracking."""

    __tablename__ = "goals"

    id: str = Field(primary_key=True)
    title: str
    description: Optional[str] = None
    type: str = "semester"  # semester | weekly | daily
    category: str = "academic"  # academic | fitness | personal | career | life
    priority: str = "medium"  # high | medium | low
    target_date: Optional[str] = None  # ISO date
    progress: int = Field(default=0, ge=0, le=100)
    status: str = "active"  # active | completed | paused | cancelled
    parent_goal_id: Optional[str] = None  # For sub-goals
    linked_task_ids: Optional[str] = None  # JSON list of task IDs
    milestones: Optional[str] = None  # JSON list of milestones
    notes: Optional[str] = None
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat())
