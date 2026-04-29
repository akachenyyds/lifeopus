"""MCP tools for LifeOps task management."""

from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP
from sqlmodel import Session, select

from backend.app.config import settings
from backend.app.database import get_engine
from backend.app.models.task import Task
from backend.app.schemas.task_schema import TaskCreate, TaskUpdate
from backend.app.services.task_service import TaskService


def register(mcp: FastMCP) -> None:
    """Register all task tools with the MCP server."""

    @mcp.tool()
    def tasks_list(
        status: Optional[str] = None,
        due_before: Optional[str] = None,
        due_after: Optional[str] = None,
        limit: int = 20,
    ) -> str:
        """List tasks, optionally filtered by status and due date."""
        limit = max(1, min(limit, 50))
        tasks = TaskService().list_all(status=status, active_only=False)

        filtered: list[Task] = []
        for task in tasks:
            due_date = task.due_at[:10] if task.due_at else None
            if due_before and (due_date is None or due_date > due_before):
                continue
            if due_after and (due_date is None or due_date < due_after):
                continue
            filtered.append(task)

        filtered.sort(key=_task_sort_key)
        filtered = filtered[:limit]

        if not filtered:
            return "No matching tasks found."

        lines = [_format_task_line(task) for task in filtered]
        return f"Found {len(filtered)} task(s):\n" + "\n".join(lines)

    @mcp.tool()
    def tasks_create(
        title: str,
        due_at: Optional[str] = None,
        start_at: Optional[str] = None,
        estimated_minutes: Optional[int] = None,
        importance: Optional[int] = None,
        urgency: Optional[int] = None,
        energy_type: Optional[str] = None,
        project: Optional[str] = None,
        tags: Optional[str] = None,
        sync_dida: bool = True,
    ) -> str:
        """Create a new task, optionally syncing it to Dida365."""
        task_in = TaskCreate(
            title=title,
            due_at=due_at,
            start_at=start_at,
            estimated_minutes=estimated_minutes,
            importance=importance or 3,
            urgency=urgency or 3,
            energy_type=energy_type or "normal",
            project=project,
            tags=_parse_tags(tags),
        )

        connector = _get_dida_connector() if sync_dida else None
        if connector is not None:
            try:
                result = connector.create_task(task_in)
            finally:
                connector.client.close()

            if result.success and result.external_id:
                task = _get_task_by_external_id(result.external_id)
                if task is not None:
                    return (
                        f'Created task "{task.title}" (ID: {task.id}). '
                        "Synced to Dida365."
                    )
                return (
                    f'Created task "{title}" and synced it to Dida365. '
                    "Local mirror lookup did not return the task row."
                )

            local_task = TaskService().create(task_in)
            return (
                f'Created task "{local_task.title}" (ID: {local_task.id}) in LifeOps. '
                f'Dida365 sync failed: {result.error}'
            )

        local_task = TaskService().create(task_in)
        return f'Created task "{local_task.title}" (ID: {local_task.id}).'

    @mcp.tool()
    def tasks_complete(
        keyword: str,
        actual_minutes: Optional[int] = None,
        sync_dida: bool = True,
    ) -> str:
        """Mark a task as done using a title keyword."""
        task_or_error = _find_task_by_keyword(keyword, active_only=True)
        if isinstance(task_or_error, str):
            return task_or_error
        task = task_or_error

        sync_note = None
        if sync_dida and task.external_id:
            connector = _get_dida_connector()
            if connector is not None:
                try:
                    result = connector.mark_done(task.id)
                finally:
                    connector.client.close()

                if result.success:
                    sync_note = "Synced completion to Dida365."
                else:
                    sync_note = f"Dida365 sync failed: {result.error}"

        updated = TaskService().mark_done(task.id, actual_minutes=actual_minutes)
        if updated is None:
            return f'Failed to mark task "{task.title}" as done.'

        response = f'Marked "{updated.title}" as done.'
        if actual_minutes is not None:
            response += f" Actual minutes: {actual_minutes}."
        if sync_note:
            response += f" {sync_note}"
        return response

    @mcp.tool()
    def tasks_cancel(keyword: str, sync_dida: bool = True) -> str:
        """Cancel a task using a title keyword."""
        task_or_error = _find_task_by_keyword(keyword, active_only=True)
        if isinstance(task_or_error, str):
            return task_or_error
        task = task_or_error

        sync_note = None
        if sync_dida and task.external_id:
            connector = _get_dida_connector()
            if connector is not None:
                try:
                    result = connector.cancel_task(task.id)
                finally:
                    connector.client.close()

                if result.success:
                    sync_note = "Synced cancellation to Dida365."
                else:
                    sync_note = f"Dida365 sync failed: {result.error}"

        updated = TaskService().update(task.id, TaskUpdate(status="cancelled"))
        if updated is None:
            return f'Failed to cancel task "{task.title}".'

        response = f'Cancelled "{updated.title}".'
        if sync_note:
            response += f" {sync_note}"
        return response

    @mcp.tool()
    def tasks_defer(keyword: str, new_due_date: str) -> str:
        """Defer a task to a new due date."""
        task_or_error = _find_task_by_keyword(keyword, active_only=True)
        if isinstance(task_or_error, str):
            return task_or_error
        task = task_or_error

        due_at = f"{new_due_date}T23:59:59"
        deferred = TaskService().defer(task.id)
        if deferred is None:
            return f'Failed to defer task "{task.title}".'

        updated = TaskService().update(task.id, TaskUpdate(due_at=due_at))
        if updated is None:
            return f'Deferred "{task.title}", but failed to update its due date.'

        sync_note = _sync_external_task_update(updated.id, TaskUpdate(due_at=due_at))
        response = (
            f'Deferred "{updated.title}" to {new_due_date}. '
            f"Defer count: {updated.defer_count}."
        )
        if sync_note:
            response += f" {sync_note}"
        return response

    @mcp.tool()
    def tasks_update(
        keyword: str,
        title: Optional[str] = None,
        due_at: Optional[str] = None,
        start_at: Optional[str] = None,
        estimated_minutes: Optional[int] = None,
        importance: Optional[int] = None,
        urgency: Optional[int] = None,
        status: Optional[str] = None,
    ) -> str:
        """Update an existing task using a title keyword."""
        task_or_error = _find_task_by_keyword(keyword, active_only=False)
        if isinstance(task_or_error, str):
            return task_or_error
        task = task_or_error

        update_data: dict[str, object] = {}
        if title is not None:
            update_data["title"] = title
        if due_at is not None:
            update_data["due_at"] = due_at
        if start_at is not None:
            update_data["start_at"] = start_at
        if estimated_minutes is not None:
            update_data["estimated_minutes"] = estimated_minutes
        if importance is not None:
            update_data["importance"] = importance
        if urgency is not None:
            update_data["urgency"] = urgency
        if status is not None:
            update_data["status"] = status

        if not update_data:
            return "No update fields were provided."

        updates = TaskUpdate(**update_data)
        updated = TaskService().update(task.id, updates)
        if updated is None:
            return f'Failed to update task "{task.title}".'

        sync_note = _sync_external_task_update(updated.id, updates)
        changes = ", ".join(f"{key}={value}" for key, value in update_data.items())
        response = f'Updated "{updated.title}": {changes}.'
        if sync_note:
            response += f" {sync_note}"
        return response


def _find_task_by_keyword(keyword: str, active_only: bool) -> Task | str:
    normalized = keyword.strip().lower()
    if not normalized:
        return "Task keyword is empty."

    tasks = TaskService().list_all(active_only=active_only)
    candidates = [task for task in tasks if normalized in task.title.lower()]
    if not candidates:
        return f'No task containing "{keyword}" was found.'

    candidates.sort(key=_task_sort_key)
    exact_title_matches = [task for task in candidates if task.title.lower() == normalized]
    if exact_title_matches:
        return exact_title_matches[0]

    if len(candidates) > 1 and not _is_unambiguous_best_match(candidates):
        titles = ", ".join(task.title for task in candidates[:3])
        return (
            f'Found {len(candidates)} matching tasks: {titles}. '
            "Please use a more specific keyword."
        )

    return candidates[0]


def _is_unambiguous_best_match(candidates: list[Task]) -> bool:
    if len(candidates) < 2:
        return True
    return _task_sort_key(candidates[0]) < _task_sort_key(candidates[1])


def _task_sort_key(task: Task) -> tuple[str, int, str]:
    due_key = task.due_at or "9999-99-99T99:99:99"
    score = -(task.importance + task.urgency)
    return (due_key, score, task.title.lower())


def _format_task_line(task: Task) -> str:
    parts = [task.title, f"[{task.status}]"]
    if task.due_at:
        parts.append(f"due={task.due_at[:16]}")
    if task.estimated_minutes:
        parts.append(f"est={task.estimated_minutes}m")
    parts.append(f"importance={task.importance}")
    parts.append(f"urgency={task.urgency}")
    return " ".join(parts)


def _parse_tags(tags: Optional[str]) -> list[str]:
    if not tags:
        return []
    return [tag.strip() for tag in tags.split(",") if tag.strip()]


def _get_task_by_external_id(external_id: str) -> Task | None:
    with Session(get_engine()) as session:
        statement = select(Task).where(Task.external_id == external_id)
        return session.exec(statement).first()


def _get_dida_connector():
    token = settings.dida_access_token
    if not token:
        return None

    from backend.app.connectors.dida_task_connector import DidaTaskConnector
    from backend.app.integrations.dida_client import DidaClient

    client = DidaClient(access_token=token)
    return DidaTaskConnector(client=client, default_project_id=settings.dida_default_project_id)


def _sync_external_task_update(task_id: str, updates: TaskUpdate) -> str | None:
    task = TaskService().get(task_id)
    if task is None or not task.external_id:
        return None

    connector = _get_dida_connector()
    if connector is None:
        return "Dida365 sync skipped: no access token configured."

    try:
        result = connector.update_task(task_id, updates)
    finally:
        connector.client.close()

    if result.success:
        return "Synced update to Dida365."
    return f"Dida365 sync failed: {result.error}"
