"""Base calendar connector interface."""

from abc import ABC, abstractmethod

from backend.app.connectors.base_task_connector import ExternalActionResult
from backend.app.schemas.calendar_schema import CalendarEventCreate


class BaseCalendarConnector(ABC):
    """Abstract base class for calendar source connectors."""

    @abstractmethod
    def sync_events(self, start_date: str, end_date: str) -> list[dict]:
        """Fetch events within a date range. Returns normalized dicts."""
        ...

    @abstractmethod
    def create_event(self, event: CalendarEventCreate) -> ExternalActionResult:
        """Create an event in the external calendar."""
        ...
