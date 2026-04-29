"""Enums for LifeOps Agent domain values.

These replace magic strings throughout the codebase to prevent typos
and enable IDE autocompletion.
"""

from enum import Enum


class TaskStatus(str, Enum):
    """Task lifecycle status."""
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"
    DEFERRED = "deferred"


class EnergyType(str, Enum):
    """Energy level required for a task."""
    DEEP_WORK = "deep_work"
    NORMAL = "normal"
    LIGHT = "light"
    MINDLESS = "mindless"


class PressureLevel(str, Enum):
    """Daily schedule pressure level."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    EXTREME = "extreme"


class BlockType(str, Enum):
    """Time block type in a daily plan."""
    DEEP_WORK = "deep_work"
    LIGHT_TASK = "light_task"
    FIXED_EVENT = "fixed_event"
    BREAK = "break"
    BUFFER = "buffer"
    REVIEW = "review"


class EventType(str, Enum):
    """Calendar event type."""
    CLASS = "class"
    EXAM = "exam"
    MEETING = "meeting"
    MEAL = "meal"
    OTHER = "other"


class FailureReason(str, Enum):
    """Reason a task was not completed."""
    DISTRACTION = "distraction"
    LOW_ENERGY = "low_energy"
    OVERPLANNING = "overplanning"
    TASK_TOO_VAGUE = "task_too_vague"
    EXTERNAL_INTERRUPT = "external_interrupt"
    TIME_CONFLICT = "time_conflict"
    SKIPPED = "skipped"
