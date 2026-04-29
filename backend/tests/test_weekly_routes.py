"""Route-level regressions for weekly and ICS import APIs."""

from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine, select

from backend.app.database import get_engine, set_engine
from backend.app.models.calendar_event import CalendarEvent
from backend.app.main import app


def test_import_ics_skips_duplicates_on_reimport(tmp_path):
    """Re-importing the same ICS payload should not create duplicate calendar events."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'weekly_routes.db'}",
        connect_args={"check_same_thread": False},
    )
    original_engine = get_engine()
    set_engine(engine)

    ics_payload = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:dup-probe-1
DTSTART:20260428T180000
DTEND:20260428T200000
SUMMARY:重复导入测试
END:VEVENT
END:VCALENDAR"""

    try:
        files = {
            "file": ("dup.ics", ics_payload.encode("utf-8"), "text/calendar"),
        }

        with TestClient(app) as client:
            first = client.post("/api/v1/calendar-events/import-ics", files=files)
            second = client.post("/api/v1/calendar-events/import-ics", files=files)

        assert first.status_code == 200
        assert first.json()["imported"] == 1
        assert first.json()["skipped_duplicates"] == 0

        assert second.status_code == 200
        assert second.json()["imported"] == 0
        assert second.json()["skipped_duplicates"] == 1

        with Session(get_engine()) as session:
            events = list(
                session.exec(
                    select(CalendarEvent).where(
                        CalendarEvent.title == "重复导入测试"
                    )
                ).all()
            )
            assert len(events) == 1
            assert events[0].external_id is not None
            assert events[0].external_id.startswith("ics:dup-probe-1:")
    finally:
        set_engine(original_engine)
