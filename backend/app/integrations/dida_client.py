"""Dida365 (TickTick) REST API client.

Uses the official Open API v1: https://developer.dida365.com/api#/openapi
Authentication: OAuth2 Bearer Token.
"""

import logging
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)


class DidaClient:
    """Thin HTTP wrapper around Dida365 Open API v1."""

    BASE_URL = "https://api.dida365.com/open/v1"

    def __init__(self, access_token: str):
        self.token = access_token
        self._client: httpx.Client | None = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                base_url=self.BASE_URL,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Content-Type": "application/json",
                },
                timeout=15.0,
            )
        return self._client

    def close(self) -> None:
        if self._client:
            self._client.close()
            self._client = None

    # ── Projects ────────────────────────────────────────────

    def list_projects(self) -> list[dict]:
        """List all projects (清单)."""
        resp = self.client.get("/project")
        resp.raise_for_status()
        projects = resp.json()
        logger.info(f"Dida: fetched {len(projects)} projects")
        return projects

    # ── Tasks ───────────────────────────────────────────────

    def get_project_data(self, project_id: str) -> dict:
        """Get all data (tasks, columns, etc.) for a project.

        Returns: {"tasks": [...], "columns": [...], ...}
        """
        resp = self.client.get(f"/project/{project_id}/data")
        resp.raise_for_status()
        return resp.json()

    def create_task(
        self,
        title: str,
        project_id: Optional[str] = None,
        content: str = "",
        start_date: Optional[str] = None,
        due_date: Optional[str] = None,
        time_zone: Optional[str] = None,
        reminders: Optional[list[str]] = None,
        repeat_flag: Optional[str] = None,
        is_all_day: Optional[bool] = None,
        priority: int = 0,
        tags: Optional[list[str]] = None,
    ) -> dict:
        """Create a task in Dida365.

        Args:
            title: Task title.
            project_id: Target project/list ID. None = inbox.
            content: Task description/notes.
            start_date: ISO 8601 start datetime string.
            due_date: ISO 8601 due/end datetime string.
            time_zone: IANA timezone name.
            reminders: Reminder trigger list.
            repeat_flag: RRULE recurrence string.
            is_all_day: Whether the task is all-day.
            priority: 0=none, 1=low, 3=medium, 5=high.
            tags: List of tag names.

        Returns: Created task dict from API.
        """
        payload: dict[str, Any] = {"title": title}

        if project_id:
            payload["projectId"] = project_id
        if content:
            payload["content"] = content
        if start_date:
            payload["startDate"] = start_date
        if due_date:
            payload["dueDate"] = due_date
        if time_zone:
            payload["timeZone"] = time_zone
        if reminders:
            payload["reminders"] = reminders
        if repeat_flag:
            payload["repeatFlag"] = repeat_flag
        if is_all_day is not None:
            payload["isAllDay"] = is_all_day
        if priority:
            payload["priority"] = priority
        if tags:
            payload["tags"] = tags

        resp = self.client.post("/task", json=payload)
        resp.raise_for_status()
        task = resp.json()
        logger.info(f"Dida: created task '{title}' (id={task.get('id', '?')})")
        return task

    def update_task(self, task_id: str, project_id: str, **fields) -> dict:
        """Update an existing task.

        Args:
            task_id: The task ID.
            project_id: The project this task belongs to.
            **fields: Fields to update (title, content, dueDate, priority, etc.)

        Returns: Updated task dict.
        """
        payload = {"id": task_id, "projectId": project_id, **fields}
        resp = self.client.post(f"/task/{task_id}", json=payload)
        resp.raise_for_status()
        task = resp.json()
        logger.info(f"Dida: updated task {task_id}")
        return task

    def complete_task(self, task_id: str, project_id: str) -> bool:
        """Mark a task as completed.

        Returns: True if successful.
        """
        resp = self.client.post(f"/project/{project_id}/task/{task_id}/complete")
        resp.raise_for_status()
        logger.info(f"Dida: completed task {task_id}")
        return True

    def delete_task(self, task_id: str, project_id: str) -> bool:
        """Delete a task.

        Returns: True if successful.
        """
        resp = self.client.delete(f"/project/{project_id}/task/{task_id}")
        resp.raise_for_status()
        logger.info(f"Dida: deleted task {task_id}")
        return True

    # ── Health check ────────────────────────────────────────

    def check_connection(self) -> dict:
        """Verify the token works by listing projects.

        Returns: {"connected": bool, "project_count": int, "error": str|None}
        """
        try:
            projects = self.list_projects()
            return {
                "connected": True,
                "project_count": len(projects),
                "error": None,
            }
        except httpx.HTTPStatusError as e:
            logger.warning(f"Dida connection check failed: {e}")
            return {
                "connected": False,
                "project_count": 0,
                "error": f"HTTP {e.response.status_code}: {e.response.text[:200]}",
            }
        except Exception as e:
            logger.error(f"Dida connection check error: {e}")
            return {
                "connected": False,
                "project_count": 0,
                "error": str(e),
            }
