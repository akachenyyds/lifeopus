"""Mock calendar connector for development and testing."""

from datetime import datetime, timedelta

from backend.app.connectors.base_calendar_connector import BaseCalendarConnector
from backend.app.connectors.base_task_connector import ExternalActionResult
from backend.app.schemas.calendar_schema import CalendarEventCreate


class MockCalendarConnector(BaseCalendarConnector):
    """Returns mock calendar events anchored to the requested date."""

    def _build_events_for_date(self, target_date: str) -> list[dict]:
        """Build mock events for a specific date.

        Events are generated relative to target_date, NOT datetime.now().
        """
        base = datetime.fromisoformat(target_date + "T00:00:00")

        return [
            {
                "id": "event_001",
                "source": "mock",
                "title": "概率论课",
                "start_at": base.replace(hour=8, minute=0).isoformat(),
                "end_at": base.replace(hour=9, minute=50).isoformat(),
                "location": "教学楼 A301",
                "event_type": "class",
                "movable": False,
            },
            {
                "id": "event_002",
                "source": "mock",
                "title": "午餐",
                "start_at": base.replace(hour=11, minute=30).isoformat(),
                "end_at": base.replace(hour=12, minute=30).isoformat(),
                "location": "食堂",
                "event_type": "meal",
                "movable": False,
            },
            {
                "id": "event_003",
                "source": "mock",
                "title": "离散数学课",
                "start_at": base.replace(hour=14, minute=0).isoformat(),
                "end_at": base.replace(hour=15, minute=50).isoformat(),
                "location": "教学楼 B201",
                "event_type": "class",
                "movable": False,
            },
            {
                "id": "event_004",
                "source": "mock",
                "title": "晚餐",
                "start_at": base.replace(hour=17, minute=30).isoformat(),
                "end_at": base.replace(hour=18, minute=30).isoformat(),
                "location": "食堂",
                "event_type": "meal",
                "movable": False,
            },
        ]

    def sync_events(self, start_date: str, end_date: str) -> list[dict]:
        """Return mock events for each date in the requested range."""
        try:
            start = datetime.fromisoformat(start_date + "T00:00:00")
            end = datetime.fromisoformat(end_date + "T00:00:00")
        except ValueError:
            # Fallback: return events for today if dates are unparseable
            return self._build_events_for_date(datetime.now().strftime("%Y-%m-%d"))

        all_events = []
        current = start
        while current <= end:
            date_str = current.strftime("%Y-%m-%d")
            all_events.extend(self._build_events_for_date(date_str))
            current += timedelta(days=1)
        return all_events

    def create_event(self, event: CalendarEventCreate) -> ExternalActionResult:
        """Simulate creating a calendar event."""
        new_id = f"event_mock_{datetime.now().strftime('%H%M%S')}"
        return ExternalActionResult(success=True, external_id=new_id)
