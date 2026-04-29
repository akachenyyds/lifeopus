"""Pydantic schemas for Task CRUD operations."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class EnergyType(str, Enum):
    DEEP_WORK = "deep_work"
    NORMAL = "normal"
    LIGHT = "light"
    MINDLESS = "mindless"


class TaskStatus(str, Enum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"
    DEFERRED = "deferred"


class TaskCreate(BaseModel):
    """Schema for creating a new task."""

    title: str
    description: Optional[str] = None
    project: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    importance: int = Field(default=3, ge=1, le=5)
    urgency: int = Field(default=3, ge=1, le=5)
    start_at: Optional[str] = None
    due_at: Optional[str] = None
    time_zone: Optional[str] = None
    repeat_flag: Optional[str] = None
    estimated_minutes: Optional[int] = Field(default=None, ge=1)
    energy_type: EnergyType = EnergyType.NORMAL
    difficulty: int = Field(default=3, ge=1, le=5)
    movable: bool = True
    source: str = "manual"


class TaskRead(BaseModel):
    """Schema for reading a task."""

    id: str
    source: str
    external_id: Optional[str] = None
    title: str
    description: Optional[str] = None
    project: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    status: TaskStatus
    priority: Optional[int] = None
    importance: int
    urgency: int
    start_at: Optional[str] = None
    due_at: Optional[str] = None
    time_zone: Optional[str] = None
    repeat_flag: Optional[str] = None
    estimated_minutes: Optional[int] = None
    actual_minutes: Optional[int] = None
    energy_type: EnergyType
    difficulty: int
    movable: bool
    defer_count: int = 0
    created_at: str
    updated_at: str

    # Computed fields for planning
    @property
    def computed_priority(self) -> float:
        """Priority score derived from importance + urgency (not stored separately)."""
        return self.importance * 2.0 + self.urgency * 2.0


class TaskUpdate(BaseModel):
    """Schema for updating a task."""

    title: Optional[str] = None
    description: Optional[str] = None
    project: Optional[str] = None
    tags: Optional[list[str]] = None
    status: Optional[TaskStatus] = None
    importance: Optional[int] = Field(default=None, ge=1, le=5)
    urgency: Optional[int] = Field(default=None, ge=1, le=5)
    start_at: Optional[str] = None
    due_at: Optional[str] = None
    time_zone: Optional[str] = None
    repeat_flag: Optional[str] = None
    estimated_minutes: Optional[int] = Field(default=None, ge=1)
    actual_minutes: Optional[int] = Field(default=None, ge=0)
    energy_type: Optional[EnergyType] = None
    difficulty: Optional[int] = Field(default=None, ge=1, le=5)
    movable: Optional[bool] = None
