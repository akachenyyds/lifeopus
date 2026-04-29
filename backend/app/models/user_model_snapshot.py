"""Database model for periodic user behavior snapshots."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class UserModelSnapshot(SQLModel, table=True):
    """A periodic snapshot of the user's behavioral patterns.

    Generated daily by MemoryService from Task, DailyReview,
    AutoReflection, and DailyStateSignal data.
    """

    __tablename__ = "user_model_snapshots"

    id: str = Field(primary_key=True)
    date: str  # YYYY-MM-DD — the day this snapshot was generated for
    window_days: int = Field(default=7)

    # ── Completion ──
    completion_rate: Optional[float] = Field(default=None)   # 0.0-1.0
    total_planned: int = Field(default=0)
    total_completed: int = Field(default=0)

    # ── Estimation accuracy ──
    avg_overrun_pct: Optional[float] = Field(default=None)   # positive = underestimate
    tasks_with_actuals: int = Field(default=0)

    # ── Deferral patterns ──
    chronic_defer_task_ids: str = Field(default="[]")         # JSON list of task IDs
    total_deferrals: int = Field(default=0)

    # ── Energy patterns ──
    low_energy_slots: str = Field(default="[]")               # JSON list e.g. ["14:00-15:00"]
    avg_energy_level: Optional[float] = Field(default=None)   # from DailyStateSignal

    # ── Failure analysis ──
    top_failure_reasons: str = Field(default="{}")             # JSON dict reason → count
    main_failure_reason: Optional[str] = Field(default=None)

    # ── Reflection sentiment ──
    reflection_keywords: str = Field(default="[]")             # JSON list of frequent tokens

    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
