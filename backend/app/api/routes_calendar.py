"""API routes for calendar event management."""

from fastapi import APIRouter, HTTPException

from backend.app.schemas.calendar_schema import CalendarEventCreate, CalendarEventRead
from backend.app.services.calendar_service import CalendarService

router = APIRouter()
calendar_service = CalendarService()


@router.post("/calendar-events", response_model=CalendarEventRead)
async def create_event(event_in: CalendarEventCreate):
    """Create a new calendar event."""
    event = calendar_service.create(event_in)
    return CalendarEventRead(
        id=event.id,
        source=event.source,
        title=event.title,
        start_at=event.start_at,
        end_at=event.end_at,
        location=event.location,
        event_type=event.event_type,
        movable=event.movable,
        created_at=event.created_at,
        updated_at=event.updated_at,
    )


@router.get("/calendar-events")
async def list_events(date: str | None = None):
    """List calendar events, optionally filtered by date (YYYY-MM-DD)."""
    if date:
        events = calendar_service.list_for_date(date)
    else:
        events = calendar_service.list_all()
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


@router.delete("/calendar-events/{event_id}")
async def delete_event(event_id: str):
    """Calendar event deletion is forbidden by policy."""
    raise HTTPException(
        status_code=403,
        detail="Calendar event deletion is forbidden per SPEC",
    )
