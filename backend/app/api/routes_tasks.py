"""API routes for task management."""

import json
import uuid
from datetime import date, datetime

from fastapi import APIRouter, HTTPException

from backend.app.database import get_session
from backend.app.models.task import Task
from backend.app.schemas.task_schema import TaskCreate, TaskRead, TaskUpdate

router = APIRouter()


@router.post("/tasks", response_model=TaskRead)
async def create_task(task_in: TaskCreate):
    """Create a new task."""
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

    return _task_to_read(task)


@router.get("/tasks", response_model=list[TaskRead])
async def list_tasks(
    status: str | None = None,
    project: str | None = None,
    active_only: bool | None = None,
):
    """List tasks with an active-only default for the main task board."""
    from sqlmodel import select

    active_filter = active_only
    if active_filter is None:
        active_filter = status is None

    with get_session() as session:
        query = select(Task)
        if status:
            query = query.where(Task.status == status)
        if project:
            query = query.where(Task.project == project)
        if active_filter and not status:
            query = query.where(Task.status.in_(["todo", "in_progress"]))
        tasks = session.exec(query).all()

    tasks = sorted(tasks, key=_focus_sort_key)
    return [_task_to_read(task) for task in tasks]


@router.get("/tasks/{task_id}", response_model=TaskRead)
async def get_task(task_id: str):
    """Get a specific task by ID."""
    with get_session() as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    return _task_to_read(task)


@router.patch("/tasks/{task_id}", response_model=TaskRead)
async def update_task(task_id: str, updates: TaskUpdate):
    """Update a task."""
    with get_session() as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")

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

    return _task_to_read(task)


def _task_to_read(task: Task) -> TaskRead:
    """Convert a Task DB model to a TaskRead schema."""
    tags = []
    if task.tags:
        try:
            tags = json.loads(task.tags)
        except (json.JSONDecodeError, TypeError):
            tags = []

    return TaskRead(
        id=task.id,
        source=task.source,
        external_id=task.external_id,
        title=task.title,
        description=task.description,
        project=task.project,
        tags=tags,
        status=task.status,
        priority=task.priority,
        importance=task.importance,
        urgency=task.urgency,
        start_at=task.start_at,
        due_at=task.due_at,
        time_zone=task.time_zone,
        repeat_flag=task.repeat_flag,
        estimated_minutes=task.estimated_minutes,
        actual_minutes=task.actual_minutes,
        energy_type=task.energy_type,
        difficulty=task.difficulty,
        movable=task.movable,
        defer_count=task.defer_count,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _focus_sort_key(task: Task) -> tuple[int, str, int, str]:
    """Prioritize today's active work, then overdue, then upcoming, then undated."""
    if not task.due_at:
        return (3, "9999-99-99T99:99:99", -(task.importance + task.urgency), task.title)

    due_date = task.due_at[:10]
    today = date.today().isoformat()
    if due_date == today:
        bucket = 0
    elif due_date < today:
        bucket = 1
    else:
        bucket = 2
    return (bucket, task.due_at, -(task.importance + task.urgency), task.title)


@router.post("/tasks/{task_id}/split")
async def split_task(task_id: str):
    """Analyze a task and suggest how to split it into subtasks."""
    with get_session() as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")

    from backend.app.agents.task_splitter_agent import TaskSplitterAgent
    agent = TaskSplitterAgent()
    result = agent.run({"task": {
        "title": task.title,
        "description": task.description,
        "estimated_minutes": task.estimated_minutes,
        "difficulty": task.difficulty,
        "energy_type": task.energy_type,
    }})
    return result


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str):
    """Soft-delete a task (marks as cancelled) and sync to Dida365 if linked.

    Per SPEC \u00a75: actual deletion is forbidden. This endpoint cancels the task instead.
    If the task was synced from Dida365, it will also be deleted there.
    """
    with get_session() as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")

        dida_synced = False
        dida_error = None

        # If linked to Dida, try to delete there first
        if task.external_id:
            from backend.app.config import settings as app_settings
            if app_settings.dida_access_token:
                from backend.app.integrations.dida_client import DidaClient
                from backend.app.connectors.dida_task_connector import DidaTaskConnector

                client = DidaClient(access_token=app_settings.dida_access_token)
                try:
                    connector = DidaTaskConnector(
                        client=client,
                        default_project_id=app_settings.dida_default_project_id,
                    )
                    result = connector.cancel_task(task_id)
                    if result.success:
                        dida_synced = True
                    else:
                        dida_error = result.error
                finally:
                    client.close()

        # Always cancel locally (even if Dida sync failed)
        task.status = "cancelled"
        task.updated_at = datetime.now().isoformat()
        session.add(task)
        session.commit()

    response = {"cancelled": True}
    if dida_synced:
        response["message"] = "\u4efb\u52a1\u5df2\u53d6\u6d88\uff0c\u5e76\u5df2\u540c\u6b65\u5220\u9664\u6ef4\u7b54\u6e05\u5355\u4e2d\u7684\u5bf9\u5e94\u4efb\u52a1\u3002"
    elif dida_error:
        response["message"] = f"\u4efb\u52a1\u5df2\u5728 LifeOps \u53d6\u6d88\uff0c\u4f46\u6ef4\u7b54\u540c\u6b65\u5931\u8d25\uff1a{dida_error}"
    else:
        response["message"] = "\u4efb\u52a1\u5df2\u53d6\u6d88\u3002"
    return response
