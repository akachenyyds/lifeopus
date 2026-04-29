"""Pydantic schemas for Daily Plan and Plan Blocks."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class PressureLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    EXTREME = "extreme"


class BlockType(str, Enum):
    DEEP_WORK = "deep_work"
    LIGHT_TASK = "light_task"
    BREAK = "break"
    REVIEW = "review"
    BUFFER = "buffer"
    FIXED_EVENT = "fixed_event"


class TopTask(BaseModel):
    """A top-priority task for the day."""

    task_id: str
    title: str
    reason: str
    minimum_success_criteria: str
    estimated_minutes: int


class TimeBlock(BaseModel):
    """A scheduled time block in the daily plan."""

    start: str  # HH:MM
    end: str  # HH:MM
    title: str
    block_type: BlockType
    task_id: Optional[str] = None
    goal: Optional[str] = None
    fallback: Optional[str] = None


class DeferredTask(BaseModel):
    """A task that was intentionally deferred."""

    task_id: str
    title: str
    reason: str


class RiskItem(BaseModel):
    """An identified risk for the day."""

    risk_type: str  # overplanning | deadline_miss | low_energy | conflict
    description: str
    severity: int = Field(ge=1, le=5)


class ProposedAction(BaseModel):
    """An action proposed by the agent, pending user confirmation."""

    action_type: str  # create_task | update_task | create_event | defer_task
    target: str  # dida | calendar | local
    title: str
    details: dict = Field(default_factory=dict)
    requires_confirmation: bool = True


class DailyPlanOutput(BaseModel):
    """The complete structured output of a daily plan generation."""

    date: str
    pressure_level: PressureLevel
    summary: str
    main_risk: str
    strategy: str
    top_3: list[TopTask]
    time_blocks: list[TimeBlock]
    deferred_tasks: list[DeferredTask] = Field(default_factory=list)
    risks: list[RiskItem] = Field(default_factory=list)
    proposed_actions: list[ProposedAction] = Field(default_factory=list)
    review_questions: list[str] = Field(default_factory=list)


class PlanningInput(BaseModel):
    """The input data bundle for plan generation."""

    date: str
    tasks: list[dict]  # Normalized task dicts
    calendar_events: list[dict]  # Normalized event dicts
    user_preferences: dict = Field(default_factory=dict)
    planning_rules: list[str] = Field(default_factory=list)
    yesterday_review: Optional[dict] = None
    estimation_history: list[dict] = Field(default_factory=list)
