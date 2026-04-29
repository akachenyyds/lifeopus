"""DB-backed task connector — reads tasks from SQLite instead of hardcoded mock data."""

from backend.app.connectors.base_task_connector import BaseTaskConnector, ExternalActionResult
from backend.app.schemas.task_schema import TaskCreate, TaskUpdate
from backend.app.services.task_service import TaskService


class DbTaskConnector(BaseTaskConnector):
    """Reads/writes tasks from the local SQLite database.

    This replaces MockTaskConnector for v0.1+ when we have persistent data.
    """

    def __init__(self):
        self._service = TaskService()

    def sync_tasks(self) -> list[dict]:
        """Fetch all active tasks from the database."""
        return self._service.get_tasks_as_dicts(active_only=True)

    def create_task(self, task: TaskCreate) -> ExternalActionResult:
        """Create a task in the database."""
        created = self._service.create(task)
        return ExternalActionResult(success=True, external_id=created.id)

    def update_task(self, task_id: str, updates: TaskUpdate) -> ExternalActionResult:
        """Update a task in the database."""
        updated = self._service.update(task_id, updates)
        if updated:
            return ExternalActionResult(success=True, external_id=task_id)
        return ExternalActionResult(success=False, error=f"Task {task_id} not found")

    def mark_done(self, task_id: str) -> ExternalActionResult:
        """Mark a task as done in the database."""
        done = self._service.mark_done(task_id)
        if done:
            return ExternalActionResult(success=True, external_id=task_id)
        return ExternalActionResult(success=False, error=f"Task {task_id} not found")
