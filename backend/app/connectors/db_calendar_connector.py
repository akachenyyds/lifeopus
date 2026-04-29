"""DB-backed calendar connector — reads events from SQLite."""

from backend.app.connectors.base_calendar_connector import BaseCalendarConnector
from backend.app.connectors.base_task_connector import ExternalActionResult
from backend.app.schemas.calendar_schema import CalendarEventCreate
from backend.app.services.calendar_service import CalendarService


class DbCalendarConnector(BaseCalendarConnector):
    """Reads/writes calendar events from the local SQLite database."""

    def __init__(self):
        self._service = CalendarService()

    def sync_events(self, start_date: str, end_date: str) -> list[dict]:
        """Fetch events from the database for a date range."""
        events = self._service.list_range(start_date, end_date)
        return [
            {
                "id": e.id,
                "source": e.source,
                "title": e.title,
                "start_at": e.start_at,
                "end_at": e.end_at,
                "location": e.location,
                "event_type": e.event_type,
                "movable": e.movable,
            }
            for e in events
        ]

    def create_event(self, event: CalendarEventCreate) -> ExternalActionResult:
        """Create an event in the database."""
        created = self._service.create(event)
        return ExternalActionResult(success=True, external_id=created.id)
