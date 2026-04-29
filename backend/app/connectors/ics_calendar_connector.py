"""ICS calendar connector — imports events from .ics files.

Parses standard iCalendar format without requiring any external API.
Handles recurring events (RRULE with BYDAY), timezone conversion, and
Chinese university schedule exports.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.app.config import settings
from backend.app.connectors.base_calendar_connector import BaseCalendarConnector
from backend.app.connectors.base_task_connector import ExternalActionResult
from backend.app.schemas.calendar_schema import CalendarEventCreate

# Day-of-week mapping for BYDAY parsing
_DAY_INDEX = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}

# Known timezone offsets (hours from UTC) for environments without tzdata
_TZ_OFFSETS: dict[str, float] = {
    "Asia/Shanghai": 8, "Asia/Chongqing": 8, "Asia/Hong_Kong": 8,
    "Asia/Taipei": 8, "Asia/Singapore": 8, "Asia/Tokyo": 9,
    "Asia/Seoul": 9, "Asia/Kolkata": 5.5,
    "US/Eastern": -5, "US/Central": -6, "US/Mountain": -7, "US/Pacific": -8,
    "America/New_York": -5, "America/Chicago": -6, "America/Los_Angeles": -8,
    "Europe/London": 0, "Europe/Berlin": 1, "Europe/Paris": 1,
    "UTC": 0, "GMT": 0,
}


def _get_tz_offset(tz_name: str) -> timedelta:
    """Get UTC offset for a timezone name. Falls back to UTC+8 if unknown."""
    # Try ZoneInfo first (works if tzdata is installed)
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(tz_name)
        # Get current offset (ignores DST transitions, acceptable for planning)
        offset = datetime.now(tz).utcoffset()
        if offset is not None:
            return offset
    except (ImportError, KeyError, Exception):
        pass

    # Fallback to known offsets
    hours = _TZ_OFFSETS.get(tz_name, _TZ_OFFSETS.get(tz_name.upper(), 8))
    return timedelta(hours=hours)


def _get_local_offset() -> timedelta:
    """Get the local timezone offset from settings."""
    return _get_tz_offset(settings.timezone)


class IcsCalendarConnector(BaseCalendarConnector):
    """Parses .ics files to extract calendar events.

    Supports:
    - Single events (VEVENT)
    - All-day events
    - Events with DTSTART/DTEND
    - RRULE recurrence expansion (FREQ, COUNT, UNTIL, INTERVAL, BYDAY)
    - UTC → local timezone conversion (follows settings.timezone)
    - TZID parameter-based timezone conversion
    - Basic SUMMARY, LOCATION, DESCRIPTION
    """

    def __init__(self, ics_path: str | Path | None = None, ics_content: str | None = None):
        """Initialize with either a file path or raw ICS content."""
        self._events: list[dict] = []
        if ics_path:
            content = Path(ics_path).read_text(encoding="utf-8")
            self._events = self._parse_ics(content)
        elif ics_content:
            self._events = self._parse_ics(ics_content)

    def sync_events(self, start_date: str, end_date: str) -> list[dict]:
        """Return parsed events that occupy any time in the date range.

        Catches cross-midnight events: an event whose start_at is before the
        range but whose end_at extends into it will still be returned.
        """
        range_start = f"{start_date}T00:00:00"
        range_end = f"{end_date}T23:59:59"

        results = []
        for e in self._events:
            start_at = e.get("start_at", "")
            end_at = e.get("end_at", start_at)

            # Include if: starts within range OR (starts before range AND ends after range start)
            if range_start <= start_at <= range_end:
                results.append(e)
            elif start_at < range_start and end_at > range_start:
                results.append(e)

        return results

    def create_event(self, event: CalendarEventCreate) -> ExternalActionResult:
        """ICS is read-only — cannot create events."""
        return ExternalActionResult(
            success=False, error="ICS connector is read-only"
        )

    def get_all_events(self) -> list[dict]:
        """Return all parsed events."""
        return self._events

    def _parse_ics(self, content: str) -> list[dict]:
        """Parse ICS content into normalized event dicts, expanding recurrences."""
        events = []
        lines = self._unfold_lines(content)

        in_event = False
        current: dict[str, str] = {}

        for line in lines:
            if line.strip() == "BEGIN:VEVENT":
                in_event = True
                current = {}
            elif line.strip() == "END:VEVENT":
                if in_event and current:
                    expanded = self._expand_event(current)
                    events.extend(expanded)
                in_event = False
                current = {}
            elif in_event:
                if ":" in line:
                    key, _, value = line.partition(":")
                    base_key = key.split(";")[0].strip().upper()
                    current[base_key] = value.strip()
                    # Preserve full key for TZID detection
                    if base_key in ("DTSTART", "DTEND"):
                        current[f"_{base_key}_RAW_KEY"] = key.strip()

        return events

    def _unfold_lines(self, content: str) -> list[str]:
        """Unfold continuation lines (lines starting with space/tab)."""
        unfolded = []
        for line in content.replace("\r\n", "\n").split("\n"):
            if line.startswith((" ", "\t")) and unfolded:
                unfolded[-1] += line[1:]
            else:
                unfolded.append(line)
        return unfolded

    # ── Recurrence expansion ────────────────────────────

    def _expand_event(self, raw: dict[str, str]) -> list[dict]:
        """Expand a single VEVENT into 1..N events (handling RRULE)."""
        base = self._normalize_event(raw)
        if not base:
            return []

        rrule_str = raw.get("RRULE", "")
        if not rrule_str:
            return [base]

        rrule = self._parse_rrule(rrule_str)
        if not rrule:
            return [base]

        freq = rrule.get("FREQ", "").upper()
        count = rrule.get("COUNT")
        until = rrule.get("UNTIL")
        interval = int(rrule.get("INTERVAL", "1"))
        byday_str = rrule.get("BYDAY", "")

        # Parse start/end for duration
        try:
            start_dt = datetime.fromisoformat(base["start_at"])
            end_dt = datetime.fromisoformat(base["end_at"])
            duration = end_dt - start_dt
        except (ValueError, KeyError):
            return [base]

        # Parse UNTIL
        until_dt = None
        if until:
            parsed = self._parse_datetime_raw(until)
            if parsed:
                try:
                    until_dt = datetime.fromisoformat(parsed)
                except ValueError:
                    pass

        max_count = int(count) if count else 365  # safety cap

        if freq == "WEEKLY" and byday_str:
            return self._expand_weekly_byday(
                base, start_dt, duration, byday_str, interval, max_count, until_dt
            )

        # Simple fixed-step expansion (DAILY, WEEKLY without BYDAY, MONTHLY)
        if freq == "DAILY":
            delta = timedelta(days=interval)
        elif freq == "WEEKLY":
            delta = timedelta(weeks=interval)
        elif freq == "MONTHLY":
            delta = timedelta(days=30 * interval)
        else:
            return [base]

        instances = [base]
        current_start = start_dt

        for _ in range(1, max_count):
            current_start = current_start + delta
            if until_dt and current_start > until_dt:
                break
            instance = dict(base)
            instance["id"] = f"ics_{uuid.uuid4().hex[:8]}"
            instance["start_at"] = current_start.isoformat()
            instance["end_at"] = (current_start + duration).isoformat()
            instances.append(instance)

        return instances

    def _expand_weekly_byday(
        self,
        base: dict,
        start_dt: datetime,
        duration: timedelta,
        byday_str: str,
        interval: int,
        max_count: int,
        until_dt: datetime | None,
    ) -> list[dict]:
        """Expand FREQ=WEEKLY with BYDAY (e.g. MO,WE,FR).

        Produces instances for each specified day of the week, advancing
        by `interval` weeks after all days in a week are emitted.
        """
        target_days = []
        for part in byday_str.split(","):
            day_abbr = part.strip().upper()[-2:]  # strip optional ordinal prefix
            if day_abbr in _DAY_INDEX:
                target_days.append(_DAY_INDEX[day_abbr])
        target_days.sort()

        if not target_days:
            return [base]

        # Find the Monday of the start week
        start_weekday = start_dt.weekday()
        week_start = start_dt - timedelta(days=start_weekday)

        instances: list[dict] = []
        week_offset = 0

        while len(instances) < max_count:
            current_week = week_start + timedelta(weeks=week_offset * interval)

            for day_idx in target_days:
                candidate = current_week + timedelta(days=day_idx)
                # Only include dates >= original start
                if candidate < start_dt.replace(hour=0, minute=0, second=0):
                    continue

                if until_dt and candidate > until_dt:
                    return instances

                candidate_start = candidate.replace(
                    hour=start_dt.hour, minute=start_dt.minute, second=start_dt.second
                )

                inst = dict(base)
                inst["id"] = f"ics_{uuid.uuid4().hex[:8]}"
                inst["start_at"] = candidate_start.isoformat()
                inst["end_at"] = (candidate_start + duration).isoformat()
                instances.append(inst)

                if len(instances) >= max_count:
                    return instances

            week_offset += 1

            # Safety: don't generate more than 2 years of events
            if week_offset > 104:
                break

        return instances

    def _parse_rrule(self, rrule_str: str) -> dict[str, str]:
        """Parse RRULE string into a dict of properties."""
        result = {}
        for part in rrule_str.split(";"):
            if "=" in part:
                key, _, value = part.partition("=")
                result[key.strip().upper()] = value.strip()
        return result

    # ── Event normalization & datetime parsing ──────────

    def _normalize_event(self, raw: dict[str, str]) -> dict | None:
        """Convert raw ICS properties to normalized event dict."""
        summary = raw.get("SUMMARY", "").strip()
        if not summary:
            return None

        # Detect timezone context from the raw key
        dtstart_raw_key = raw.get("_DTSTART_RAW_KEY", "DTSTART")
        dtend_raw_key = raw.get("_DTEND_RAW_KEY", "DTEND")

        start_at = self._parse_datetime_smart(dtstart_raw_key, raw.get("DTSTART", ""))
        end_at = self._parse_datetime_smart(dtend_raw_key, raw.get("DTEND", ""))

        if not start_at:
            return None

        if not end_at:
            try:
                dt = datetime.fromisoformat(start_at)
                end_at = (dt + timedelta(hours=1)).isoformat()
            except ValueError:
                end_at = start_at

        location = raw.get("LOCATION", "").strip() or None
        event_type = self._guess_event_type(summary)
        uid = raw.get("UID", "")

        return {
            "id": f"ics_{uuid.uuid4().hex[:8]}",
            "source": "ics",
            "title": summary,
            "start_at": start_at,
            "end_at": end_at,
            "location": location,
            "event_type": event_type,
            "movable": False,
            "uid": uid,  # preserved for dedup during import
        }

    def _parse_datetime_smart(self, raw_key: str, value: str) -> str | None:
        """Parse datetime considering both Z suffix and TZID parameter.

        Examples:
        - DTSTART:20260426T080000          → local, no conversion
        - DTSTART:20260426T000000Z         → UTC, convert to local
        - DTSTART;TZID=UTC:20260426T000000 → UTC, convert to local
        - DTSTART;TZID=Asia/Shanghai:...   → already local, no conversion
        """
        if not value:
            return None

        is_utc = value.strip().endswith("Z")

        # Check for TZID parameter
        source_tz_name = None
        if "TZID=" in raw_key.upper():
            match = re.search(r"TZID=([^\s;:]+)", raw_key, re.IGNORECASE)
            if match:
                source_tz_name = match.group(1)

        return self._parse_datetime_raw(
            value, is_utc=is_utc, source_tz_name=source_tz_name
        )

    def _parse_datetime_raw(
        self, value: str, *, is_utc: bool = False, source_tz_name: str | None = None
    ) -> str | None:
        """Parse ICS datetime formats to ISO 8601 local time.

        Handles:
        - 20260426T080000 (local)
        - 20260426T080000Z (UTC → converted to local timezone)
        - TZID-sourced times (converted from source tz to local)
        - 20260426 (all-day)
        """
        if not value:
            return None

        value = value.strip()

        # All-day event (date only)
        if len(value) == 8 and value.isdigit():
            return f"{value[:4]}-{value[4:6]}-{value[6:8]}T00:00:00"

        clean = value.rstrip("Z")

        if "T" not in clean:
            return None

        try:
            date_part, time_part = clean.split("T")
            year = int(date_part[:4])
            month = int(date_part[4:6])
            day = int(date_part[6:8])
            hour = int(time_part[:2])
            minute = int(time_part[2:4])
            second = int(time_part[4:6]) if len(time_part) >= 6 else 0

            dt = datetime(year, month, day, hour, minute, second)
        except (ValueError, IndexError):
            return None

        local_offset = _get_local_offset()

        # Determine source timezone offset
        source_offset = None
        if is_utc:
            source_offset = timedelta(0)
        elif source_tz_name:
            tz_upper = source_tz_name.upper()
            if tz_upper in ("UTC", "GMT", "Z"):
                source_offset = timedelta(0)
            else:
                source_offset = _get_tz_offset(source_tz_name)

        if source_offset is not None:
            # Convert: subtract source offset, add local offset
            utc_dt = dt - source_offset
            local_dt = utc_dt + local_offset
            return local_dt.strftime("%Y-%m-%dT%H:%M:%S")

        # No TZ info: assume already local
        return f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}"

    def _guess_event_type(self, title: str) -> str:
        """Guess event type from title keywords."""
        title_lower = title.lower()
        if any(k in title_lower for k in ["课", "class", "lecture", "课程"]):
            return "class"
        if any(k in title_lower for k in ["考试", "exam", "test", "quiz"]):
            return "exam"
        if any(k in title_lower for k in ["会议", "meeting", "讨论"]):
            return "meeting"
        if any(k in title_lower for k in ["午餐", "晚餐", "早餐", "meal", "lunch", "dinner"]):
            return "meal"
        return "other"
