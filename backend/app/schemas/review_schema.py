"""Pydantic schemas for Reviews."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class FailureReason(str, Enum):
    TIME_UNDERESTIMATED = "time_underestimated"
    TASK_TOO_VAGUE = "task_too_vague"
    LOW_ENERGY = "low_energy"
    DISTRACTION = "distraction"
    UNEXPECTED_EVENT = "unexpected_event"
    EMOTIONAL_RESISTANCE = "emotional_resistance"
    DEPENDENCY_BLOCKED = "dependency_blocked"
    OVERPLANNING = "overplanning"
    UNCLEAR_PRIORITY = "unclear_priority"


class TaskCompletion(BaseModel):
    """User-reported completion status for a planned task."""

    task_id: str
    completed: bool
    actual_minutes: Optional[int] = None
    failure_reason: Optional[FailureReason] = None
    notes: Optional[str] = None

    @field_validator("failure_reason", mode="before")
    @classmethod
    def normalize_failure_reason_aliases(cls, value):
        """Map legacy frontend values to the canonical enum."""
        if value == "external_interrupt":
            return FailureReason.UNEXPECTED_EVENT.value
        return value


class DailyReviewInput(BaseModel):
    """User input for nightly review."""

    date: str
    plan_id: Optional[str] = None
    energy_level: int = Field(ge=1, le=5)
    task_completions: list[TaskCompletion] = Field(default_factory=list)
    overall_notes: Optional[str] = None
    distraction_apps: list[str] = Field(default_factory=list)


class DailyReviewOutput(BaseModel):
    """Agent-generated review analysis."""

    date: str
    completion_rate: float
    total_planned_tasks: int
    total_completed_tasks: int
    estimation_errors: list[dict] = Field(default_factory=list)  # task_id, estimated, actual, delta
    failure_reasons_distribution: dict[str, int] = Field(default_factory=dict)
    main_failure_reason: Optional[str] = None
    lessons: list[str] = Field(default_factory=list)
    tomorrow_adjustments: list[str] = Field(default_factory=list)
    preference_updates: list[dict] = Field(default_factory=list)
