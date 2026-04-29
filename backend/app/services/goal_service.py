"""Goal service — CRUD + progress tracking.

Handles goal lifecycle: create → track progress → complete.
"""

import json
import logging
import uuid
from datetime import datetime

from backend.app.database import get_session
from backend.app.models.goal import Goal

logger = logging.getLogger(__name__)


class GoalService:
    """Manages goals and their relationship to tasks."""

    def create_goal(
        self,
        title: str,
        type: str = "semester",
        category: str = "academic",
        priority: str = "medium",
        target_date: str | None = None,
        description: str | None = None,
        parent_goal_id: str | None = None,
    ) -> Goal:
        """Create a new goal."""
        goal = Goal(
            id=str(uuid.uuid4()),
            title=title,
            type=type,
            category=category,
            priority=priority,
            target_date=target_date,
            description=description,
            parent_goal_id=parent_goal_id,
        )
        with get_session() as session:
            session.add(goal)
            session.commit()
            session.refresh(goal)
        logger.info(f"Created goal: '{title}' ({type}/{category})")
        return goal

    def get_active_goals(self, type: str | None = None) -> list[dict]:
        """Get all active goals, optionally filtered by type."""
        with get_session() as session:
            from sqlmodel import select
            stmt = select(Goal).where(Goal.status == "active")
            if type:
                stmt = stmt.where(Goal.type == type)
            goals = session.exec(stmt).all()
            return [g.model_dump() for g in goals]

    def get_goal(self, goal_id: str) -> dict | None:
        """Get a single goal by ID."""
        with get_session() as session:
            goal = session.get(Goal, goal_id)
            return goal.model_dump() if goal else None

    def update_progress(self, goal_id: str, progress: int) -> dict | None:
        """Update goal progress (0-100)."""
        progress = max(0, min(100, progress))
        with get_session() as session:
            goal = session.get(Goal, goal_id)
            if not goal:
                return None
            goal.progress = progress
            goal.status = "completed" if progress >= 100 else "active"
            goal.updated_at = datetime.now().isoformat()
            session.add(goal)
            session.commit()
            session.refresh(goal)
            logger.info(f"Goal {goal_id}: progress → {progress}%")
            return goal.model_dump()

    def link_task(self, goal_id: str, task_id: str) -> None:
        """Link a task to a goal for progress tracking."""
        with get_session() as session:
            goal = session.get(Goal, goal_id)
            if not goal:
                return
            existing = json.loads(goal.linked_task_ids or "[]")
            if task_id not in existing:
                existing.append(task_id)
                goal.linked_task_ids = json.dumps(existing)
                goal.updated_at = datetime.now().isoformat()
                session.add(goal)
                session.commit()

    def get_goals_summary(self) -> str:
        """Get a formatted summary of all active goals for prompt injection."""
        try:
            goals = self.get_active_goals()
        except Exception:
            return "暂无活跃目标"
        if not goals:
            return "暂无活跃目标"

        lines = []
        for g in goals:
            priority_icon = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(
                g["priority"], "⚪"
            )
            bar = f"{'█' * (g['progress'] // 10)}{'░' * (10 - g['progress'] // 10)}"
            lines.append(
                f"  {priority_icon} {g['title']} [{bar}] {g['progress']}%"
            )
        return "\n".join(lines)

    def seed_initial_goals(self) -> None:
        """Seed initial goals from user profile if table is empty."""
        existing = self.get_active_goals()
        if existing:
            return

        from backend.app.data.user_profile import USER_PROFILE

        for g in USER_PROFILE.get("semester_goals", []):
            self.create_goal(
                title=g["title"],
                type="semester",
                category=g.get("category", "academic"),
                priority=g.get("priority", "medium"),
                target_date="2026-07-01",
            )
        logger.info("Seeded initial goals from user profile")


# Singleton
_goal_service: GoalService | None = None


def get_goal_service() -> GoalService:
    """Get or create the goal service singleton."""
    global _goal_service
    if _goal_service is None:
        _goal_service = GoalService()
    return _goal_service
