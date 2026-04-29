"""Base task connector interface.

All task source integrations (Dida365, GitHub, etc.) must implement this interface.
"""

from abc import ABC, abstractmethod

from backend.app.schemas.task_schema import TaskCreate, TaskRead, TaskUpdate


class ExternalActionResult:
    """Result of an external write operation."""

    def __init__(self, success: bool, external_id: str | None = None, error: str | None = None):
        self.success = success
        self.external_id = external_id
        self.error = error

    def __repr__(self) -> str:
        return f"ExternalActionResult(success={self.success}, external_id={self.external_id})"


class BaseTaskConnector(ABC):
    """Abstract base class for task source connectors."""

    @abstractmethod
    def sync_tasks(self) -> list[dict]:
        """Fetch all tasks from the external source. Returns normalized dicts."""
        ...

    @abstractmethod
    def create_task(self, task: TaskCreate) -> ExternalActionResult:
        """Create a task in the external system."""
        ...

    @abstractmethod
    def update_task(self, task_id: str, updates: TaskUpdate) -> ExternalActionResult:
        """Update a task in the external system."""
        ...

    @abstractmethod
    def mark_done(self, task_id: str) -> ExternalActionResult:
        """Mark a task as done in the external system."""
        ...
