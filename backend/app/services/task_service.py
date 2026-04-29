"""Task service — CRUD operations backed by SQLite."""

import json
import uuid
from datetime import datetime

from sqlmodel import Session, select

from backend.app.database import get_session
from backend.app.models.task import Task
from backend.app.schemas.task_schema import TaskCreate, TaskRead, TaskStatus, TaskUpdate


class TaskService:
    """Manages task persistence and queries."""

    def create(self, task_in: TaskCreate) -> Task:
        """Create a new task and persist to DB."""
        task = Task(
            id=f"task_{uuid.uuid4().hex[:8]}",
            source=task_in.source,
            title=task_in.title,
            description=task_in.description,
            project=task_in.project,
            tags=json.dumps(task_in.tags),
            status="todo",
            importance=task_in.importance,
            urgency=task_in.urgency,
            start_at=task_in.start_at,
            due_at=task_in.due_at,
            time_zone=task_in.time_zone,
            repeat_flag=task_in.repeat_flag,
            estimated_minutes=task_in.estimated_minutes,
            energy_type=task_in.energy_type.value,
            difficulty=task_in.difficulty,
            movable=task_in.movable,
        )
        with get_session() as session:
            session.add(task)
            session.commit()
            session.refresh(task)
        return task

    def get(self, task_id: str) -> Task | None:
        """Get a task by ID."""
        with get_session() as session:
            return session.get(Task, task_id)

    def list_all(
        self,
        status: str | None = None,
        project: str | None = None,
        active_only: bool = False,
    ) -> list[Task]:
        """List tasks with optional filters."""
        with get_session() as session:
            query = select(Task)
            if status:
                query = query.where(Task.status == status)
            if project:
                query = query.where(Task.project == project)
            if active_only:
                query = query.where(Task.status.in_(["todo", "in_progress"]))
            return list(session.exec(query).all())

    def update(self, task_id: str, updates: TaskUpdate) -> Task | None:
        """Update a task's fields."""
        with get_session() as session:
            task = session.get(Task, task_id)
            if not task:
                return None
            update_data = updates.model_dump(exclude_none=True)
            if "tags" in update_data:
                update_data["tags"] = json.dumps(update_data["tags"])
            if "energy_type" in update_data:
                update_data["energy_type"] = update_data["energy_type"].value
            if "status" in update_data:
                update_data["status"] = update_data["status"].value
            for key, value in update_data.items():
                setattr(task, key, value)
            task.updated_at = datetime.now().isoformat()
            session.add(task)
            session.commit()
            session.refresh(task)
        return task

    def mark_done(self, task_id: str, actual_minutes: int | None = None) -> Task | None:
        """Mark a task as done, optionally recording actual time."""
        with get_session() as session:
            task = session.get(Task, task_id)
            if not task:
                return None
            task.status = "done"
            if actual_minutes is not None:
                task.actual_minutes = actual_minutes
            task.updated_at = datetime.now().isoformat()
            session.add(task)
            session.commit()
            session.refresh(task)
        return task

    def defer(self, task_id: str) -> Task | None:
        """Defer a task, incrementing its defer count."""
        with get_session() as session:
            task = session.get(Task, task_id)
            if not task:
                return None
            task.status = "deferred"
            task.defer_count += 1
            task.updated_at = datetime.now().isoformat()
            session.add(task)
            session.commit()
            session.refresh(task)
        return task

    def get_tasks_as_dicts(self, active_only: bool = True) -> list[dict]:
        """Get tasks as normalized dicts for the planning engine."""
        tasks = self.list_all(active_only=active_only)
        result = []
        for t in tasks:
            tags = []
            if t.tags:
                try:
                    tags = json.loads(t.tags)
                except (json.JSONDecodeError, TypeError):
                    pass
            result.append({
                "id": t.id,
                "source": t.source,
                "title": t.title,
                "description": t.description,
                "project": t.project,
                "tags": tags,
                "status": t.status,
                "importance": t.importance,
                "urgency": t.urgency,
                "start_at": t.start_at,
                "due_at": t.due_at,
                "time_zone": t.time_zone,
                "repeat_flag": t.repeat_flag,
                "estimated_minutes": t.estimated_minutes,
                "actual_minutes": t.actual_minutes,
                "energy_type": t.energy_type,
                "difficulty": t.difficulty,
                "movable": t.movable,
                "defer_count": t.defer_count,
            })
        return result
