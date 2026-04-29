"""Time utility functions for planning.

Handles available slot calculation, time overlap detection, and time block management.
"""

from datetime import datetime, timedelta


def parse_time(time_str: str) -> datetime:
    """Parse HH:MM string to a datetime object (date set to today)."""
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    parts = time_str.split(":")
    return today.replace(hour=int(parts[0]), minute=int(parts[1]))


def time_to_minutes(time_str: str) -> int:
    """Convert HH:MM to minutes since midnight."""
    parts = time_str.split(":")
    return int(parts[0]) * 60 + int(parts[1])


def minutes_to_time(minutes: int) -> str:
    """Convert minutes since midnight to HH:MM."""
    h = minutes // 60
    m = minutes % 60
    return f"{h:02d}:{m:02d}"


def slot_duration_minutes(start: str, end: str) -> int:
    """Calculate duration in minutes between two HH:MM strings.

    Handles overnight wrapping (e.g., 18:30 to 02:00 = 450 minutes).
    """
    s = time_to_minutes(start)
    e = time_to_minutes(end)
    if e <= s:
        e += 24 * 60  # overnight
    return e - s


def slots_overlap(s1_start: str, s1_end: str, s2_start: str, s2_end: str) -> bool:
    """Check if two time slots overlap."""
    a_start = time_to_minutes(s1_start)
    a_end = time_to_minutes(s1_end)
    b_start = time_to_minutes(s2_start)
    b_end = time_to_minutes(s2_end)
    return a_start < b_end and b_start < a_end


def calculate_free_slots(
    day_start: str,
    day_end: str,
    occupied_slots: list[tuple[str, str]],
    min_slot_minutes: int = 20,
) -> list[tuple[str, str]]:
    """Calculate free time slots in a day after removing occupied slots.

    Args:
        day_start: Day start time (HH:MM), e.g., "08:00"
        day_end: Day end time (HH:MM), e.g., "02:00" (next day treated as 26:00)
        occupied_slots: List of (start, end) tuples for fixed events
        min_slot_minutes: Minimum slot duration to keep

    Returns:
        List of (start, end) free slot tuples
    """
    start_m = time_to_minutes(day_start)
    end_m = time_to_minutes(day_end)

    # Handle day_end < day_start (e.g., sleep at 02:00 = 26:00)
    if end_m <= start_m:
        end_m += 24 * 60

    # Convert occupied slots to minutes
    occupied = []
    for occ_start, occ_end in occupied_slots:
        os_m = time_to_minutes(occ_start)
        oe_m = time_to_minutes(occ_end)
        if oe_m <= os_m:
            oe_m += 24 * 60
        occupied.append((os_m, oe_m))

    # Sort occupied slots
    occupied.sort(key=lambda x: x[0])

    # Find gaps
    free: list[tuple[str, str]] = []
    cursor = start_m

    for occ_start, occ_end in occupied:
        if occ_start > cursor:
            gap = occ_start - cursor
            if gap >= min_slot_minutes:
                free.append((minutes_to_time(cursor % (24 * 60)), minutes_to_time(occ_start % (24 * 60))))
        cursor = max(cursor, occ_end)

    # Final gap after last event
    if end_m > cursor:
        gap = end_m - cursor
        if gap >= min_slot_minutes:
            free.append((minutes_to_time(cursor % (24 * 60)), minutes_to_time(end_m % (24 * 60))))

    return free


def total_available_minutes(free_slots: list[tuple[str, str]]) -> int:
    """Sum up total available minutes from free slots."""
    total = 0
    for start, end in free_slots:
        total += slot_duration_minutes(start, end)
    return total


def extract_time_from_iso(iso_string: str) -> str:
    """Extract HH:MM from an ISO 8601 datetime string."""
    try:
        dt = datetime.fromisoformat(iso_string)
        return dt.strftime("%H:%M")
    except (ValueError, TypeError):
        return "00:00"
