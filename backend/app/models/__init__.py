"""Model imports used to register SQLModel metadata."""

from backend.app.models.auto_reflection import AutoReflection
from backend.app.models.calendar_event import CalendarEvent
from backend.app.models.daily_plan import DailyPlan, PlanBlock
from backend.app.models.daily_state_signal import DailyStateSignal
from backend.app.models.goal import Goal
from backend.app.models.inbox_event import InboxEvent
from backend.app.models.preference import AuditLog, PlanningRule, UserPreference
from backend.app.models.review import DailyReview
from backend.app.models.task import Task
from backend.app.models.user_model_snapshot import UserModelSnapshot

__all__ = [
    "AutoReflection",
    "AuditLog",
    "CalendarEvent",
    "DailyPlan",
    "DailyReview",
    "DailyStateSignal",
    "Goal",
    "InboxEvent",
    "PlanBlock",
    "PlanningRule",
    "Task",
    "UserModelSnapshot",
    "UserPreference",
]
