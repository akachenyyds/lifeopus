"""Database models for user preferences and planning rules."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class UserPreference(SQLModel, table=True):
    """Key-value store for user preferences."""

    __tablename__ = "user_preferences"

    id: str = Field(primary_key=True)
    key: str = Field(unique=True)
    value: str
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat())


class PlanningRule(SQLModel, table=True):
    """User-defined or system planning rules."""

    __tablename__ = "planning_rules"

    id: str = Field(primary_key=True)
    rule_name: str
    rule_text: str  # Human-readable rule description
    priority: int = Field(default=5)  # 1-10, higher = more important
    enabled: bool = Field(default=True)
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())


class AuditLog(SQLModel, table=True):
    """Audit log for all agent actions."""

    __tablename__ = "audit_logs"

    id: str = Field(primary_key=True)
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())
    agent: str  # Which agent performed the action
    action_type: str  # generate_plan | approve_plan | execute_action | review
    input_summary: Optional[str] = Field(default=None)
    output_json: Optional[str] = Field(default=None)
    proposed_actions_json: Optional[str] = Field(default=None)
    user_approved: Optional[bool] = Field(default=None)
    executed: bool = Field(default=False)
    error: Optional[str] = Field(default=None)
