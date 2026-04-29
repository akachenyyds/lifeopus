"""Course timetable data — imported from Dida365 calendar.

This is the user's fixed weekly class schedule. The planning engine
uses this to avoid scheduling tasks during class time.

Source: Dida365 calendar (extracted 2026-04-26)
"""

# Each entry: (weekday 0=Mon, start_time, end_time, course_name, location)
WEEKLY_TIMETABLE = [
    # ── Monday ──────────────────────────────────────────
    (0, "13:40", "15:15", "概率论与数理统计", "锦绣楼T502"),

    # ── Tuesday ─────────────────────────────────────────
    (1, "09:55", "11:30", "马克思主义基本原理", "锦绣楼T501"),
    (1, "13:40", "15:15", "离散数学", "丹青楼218"),

    # ── Wednesday ───────────────────────────────────────
    (2, "08:00", "09:35", "概率论与数理统计", "锦绣楼T502"),
    (2, "09:55", "11:30", "跨文化交际", "丹青楼613"),  # 8, 16周测试

    # ── Thursday ────────────────────────────────────────
    (3, "08:00", "09:35", "概率论与数理统计", "锦绣楼T502"),
    (3, "09:55", "11:30", "离散数学", "锦绣楼206"),
    (3, "15:35", "17:10", "马克思主义基本原理", "锦绣楼T501"),

    # ── Friday ──────────────────────────────────────────
    (4, "09:55", "11:30", "体育4", "轮滑场地"),
    (4, "13:40", "15:15", "转动惯量", "锦绣楼101"),

    # ── Saturday ────────────────────────────────────────
    (5, "13:40", "15:15", "Python数据可视化", "丹青楼101"),
    (5, "15:35", "17:10", "Python数据可视化", "丹青楼101"),

    # ── Sunday ──────────────────────────────────────────
    # No regular classes
]

# Daily routines (not classes, but fixed time blocks)
DAILY_ROUTINES = [
    ("07:00", "08:00", "起床+早饭"),
]

WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def get_classes_for_weekday(weekday: int) -> list[dict]:
    """Get all classes for a given weekday (0=Monday).

    Returns list of dicts with keys: start, end, name, location
    """
    return [
        {"start": start, "end": end, "name": name, "location": loc}
        for wd, start, end, name, loc in WEEKLY_TIMETABLE
        if wd == weekday
    ]


def get_blocked_times_for_weekday(weekday: int) -> list[dict]:
    """Get all blocked time ranges for a given weekday.

    Includes both classes and daily routines.
    """
    blocks = get_classes_for_weekday(weekday)
    blocks.extend(
        {"start": start, "end": end, "name": name, "location": ""}
        for start, end, name in DAILY_ROUTINES
    )
    return sorted(blocks, key=lambda b: b["start"])


def format_today_schedule(weekday: int) -> str:
    """Format today's class schedule as a readable string.

    Only shows classes, NOT daily routines (those are for planning engine only).
    """
    classes = get_classes_for_weekday(weekday)
    day_name = WEEKDAY_NAMES[weekday]

    if not classes:
        return f"{day_name}：无课，全天可安排"

    lines = [f"📅 {day_name}课表："]
    for c in classes:
        loc = f" @ {c['location']}" if c.get("location") else ""
        lines.append(f"  {c['start']}-{c['end']} {c['name']}{loc}")
    return "\n".join(lines)
