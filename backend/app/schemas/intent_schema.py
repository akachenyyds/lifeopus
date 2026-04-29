"""Pydantic schemas for DeepSeek intent parsing."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class IntentType(str, Enum):
    """All supported intent types."""

    CREATE_TASK = "create_task"
    UPDATE_TASK = "update_task"
    COMPLETE_TASK = "complete_task"
    CANCEL_TASK = "cancel_task"
    CREATE_CALENDAR_EVENT = "create_calendar_event"
    GENERAL_CHAT = "general_chat"
    LOG_MOOD = "log_mood"
    LOG_NOTE = "log_note"
    QUERY_TODAY_TASKS = "query_today_tasks"
    QUERY_WEEK_TASKS = "query_week_tasks"
    QUERY_SCHEDULE = "query_schedule"
    QUERY_GOALS = "query_goals"
    CREATE_GOAL = "create_goal"
    ADJUST_SCHEDULE = "adjust_schedule"
    BATCH = "batch"
    UNKNOWN = "unknown"


class TaskIntentPayload(BaseModel):
    """Extracted task fields from natural language."""

    title: str
    start_at: Optional[str] = None
    due_at: Optional[str] = None  # ISO 8601 or natural language date
    time_zone: Optional[str] = None
    repeat_flag: Optional[str] = None
    priority: Optional[str] = None  # high | medium | low
    project: Optional[str] = None
    estimated_minutes: Optional[int] = None
    tags: Optional[list[str]] = None


class EventIntentPayload(BaseModel):
    """Extracted calendar event fields."""

    title: str
    start_at: Optional[str] = None
    end_at: Optional[str] = None
    time_zone: Optional[str] = None
    repeat_flag: Optional[str] = None
    location: Optional[str] = None


class MoodIntentPayload(BaseModel):
    """Extracted mood/state fields."""

    mood_label: str  # happy | neutral | tired | frustrated | anxious
    energy_level: Optional[int] = Field(default=None, ge=1, le=5)
    stress_level: Optional[int] = Field(default=None, ge=1, le=5)


class QueryIntentPayload(BaseModel):
    """Extracted query parameters."""

    scope: str = "today"  # today | week | project
    filter_priority: Optional[str] = None
    target_date: Optional[str] = None
    time_period: Optional[str] = None  # morning | afternoon | evening


class CompleteTaskPayload(BaseModel):
    """Extracted task completion info."""

    task_keyword: str  # Keyword to match against existing tasks


class ParsedIntent(BaseModel):
    """The complete structured output from DeepSeek intent parsing."""

    intent: IntentType
    confidence: float = Field(ge=0.0, le=1.0)
    task: Optional[TaskIntentPayload] = None
    event: Optional[EventIntentPayload] = None
    mood: Optional[MoodIntentPayload] = None
    query: Optional[QueryIntentPayload] = None
    complete: Optional[CompleteTaskPayload] = None
    reply: str  # Short reply to send back to user
    # For batch (multi-intent) messages: the sub-intents live here
    sub_intents: Optional[list["ParsedIntent"]] = None
