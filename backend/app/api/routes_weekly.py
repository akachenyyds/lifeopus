"""API routes for weekly reviews and audit logs."""

from fastapi import APIRouter, UploadFile, File
from pydantic import BaseModel, Field
from datetime import datetime, timedelta

from backend.app.services.weekly_review_service import WeeklyReviewService
from backend.app.services.audit_service import AuditService
from backend.app.connectors.ics_calendar_connector import IcsCalendarConnector
from backend.app.services.calendar_service import CalendarService
from backend.app.schemas.calendar_schema import CalendarEventCreate

router = APIRouter()
weekly_service = WeeklyReviewService()
audit_service = AuditService()


# --- Weekly Review ---

@router.get("/reviews/weekly")
async def generate_weekly_review(
    week_end: str | None = None,
    export_md: bool = True,
):
    """Generate a weekly review report.

    Args:
        week_end: End date of the week (YYYY-MM-DD). Defaults to today.
        export_md: Whether to also export as Markdown.
    """
    if not week_end:
        week_end = datetime.now().strftime("%Y-%m-%d")

    report = weekly_service.generate_weekly_review(week_end)

    md_path = None
    if export_md:
        weekly_service.export_weekly_markdown(report)
        md_path = f"data/markdown_logs/{report['week_start']}_to_{report['week_end']}_weekly_review.md"

    return {
        "report": report,
        "markdown_exported": md_path,
    }


# --- Audit Logs ---

@router.get("/audit-logs")
async def list_audit_logs(limit: int = 20, agent: str | None = None):
    """List recent audit logs."""
    return audit_service.list_logs(limit=limit, agent=agent)


# --- ICS Calendar Import ---

@router.post("/calendar-events/import-ics")
async def import_ics(file: UploadFile = File(...)):
    """Import calendar events from an uploaded .ics file.

    Parses the ICS file and saves all events to the database.
    Uses UID-based dedup: re-importing the same ICS file won't create duplicates.
    Returns the number of events imported and skipped.
    """
    content = await file.read()
    ics_text = content.decode("utf-8")

    connector = IcsCalendarConnector(ics_content=ics_text)
    parsed_events = connector.get_all_events()

    cal_service = CalendarService()
    imported = 0
    skipped = 0

    for event_dict in parsed_events:
        try:
            # Build a stable external_id from UID + start_at for dedup
            uid = event_dict.get("uid", "")
            start_at = event_dict["start_at"]
            external_id = f"ics:{uid}:{start_at}" if uid else ""

            # Check for existing event with same external_id
            if external_id and cal_service.find_by_external_id(external_id):
                skipped += 1
                continue

            event_in = CalendarEventCreate(
                title=event_dict["title"],
                start_at=start_at,
                end_at=event_dict["end_at"],
                location=event_dict.get("location"),
                event_type=event_dict.get("event_type", "other"),
                source="ics",
            )
            created = cal_service.create(event_in, external_id=external_id or None)
            imported += 1
        except Exception:
            continue  # Skip malformed events

    return {
        "filename": file.filename,
        "total_parsed": len(parsed_events),
        "imported": imported,
        "skipped_duplicates": skipped,
    }
