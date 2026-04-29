"""Risk assessment service.

Implements deterministic risk scoring based on the SPEC formula.
Does NOT use LLM — pure rule-based computation.
"""

from datetime import datetime


def calculate_task_score(task: dict, date: str) -> float:
    """Calculate priority score for a task using the SPEC formula.

    score = 2.0 * importance
          + 2.0 * urgency
          + 1.5 * deadline_pressure
          + 1.0 * difficulty
          + 1.0 * historical_delay_penalty
          - 1.0 * optionality
    """
    importance = task.get("importance", 3)
    urgency = task.get("urgency", 3)
    difficulty = task.get("difficulty", 3)
    defer_count = task.get("defer_count", 0)

    deadline_pressure = _calculate_deadline_pressure(task.get("due_at"), date)
    optionality = max(0, 3 - importance)
    delay_penalty = min(defer_count, 3)

    return (
        2.0 * importance
        + 2.0 * urgency
        + 1.5 * deadline_pressure
        + 1.0 * difficulty
        + 1.0 * delay_penalty
        - 1.0 * optionality
    )


def _calculate_deadline_pressure(due_at: str | None, date: str) -> int:
    """Calculate deadline pressure from 1-5.

    今天到期 = 5
    1-2 天内 = 4
    3-5 天内 = 3
    1 周内   = 2
    无 DDL   = 1
    """
    if not due_at:
        return 1

    try:
        due_date = datetime.fromisoformat(due_at)
        today = datetime.fromisoformat(date + "T00:00:00")
        days_until = (due_date - today).days

        if days_until <= 0:
            return 5
        elif days_until <= 2:
            return 4
        elif days_until <= 5:
            return 3
        elif days_until <= 7:
            return 2
        else:
            return 1
    except ValueError:
        return 1


def assess_daily_pressure(
    tasks: list[dict],
    total_available_minutes: int,
    date: str,
) -> str:
    """Assess overall daily pressure level.

    Returns: low | medium | high | extreme
    """
    total_estimated = sum((t.get("estimated_minutes") or 60) for t in tasks)
    urgent_count = sum(1 for t in tasks if t.get("urgency", 3) >= 4)
    deadline_today = sum(
        1 for t in tasks if t.get("due_at") and t["due_at"][:10] <= date
    )

    # Pressure ratio
    if total_available_minutes > 0:
        load_ratio = total_estimated / total_available_minutes
    else:
        load_ratio = float("inf")

    if deadline_today >= 2 or load_ratio > 1.2 or (urgent_count >= 3):
        return "extreme"
    elif deadline_today >= 1 or load_ratio > 0.85 or urgent_count >= 2:
        return "high"
    elif load_ratio > 0.5 or urgent_count >= 1:
        return "medium"
    else:
        return "low"


def identify_risks(
    tasks: list[dict],
    total_estimated: int,
    total_available: int,
    deep_work_count: int,
    date: str,
) -> list[dict]:
    """Identify planning risks."""
    risks = []

    if total_estimated > total_available:
        risks.append({
            "risk_type": "overplanning",
            "description": f"今日待办总估时 ({total_estimated}min) 超过可用时间 ({total_available}min)。",
            "severity": 4,
        })

    deadline_today = sum(
        1 for t in tasks if t.get("due_at") and t["due_at"][:10] <= date
    )
    if deadline_today >= 1:
        risks.append({
            "risk_type": "deadline_miss",
            "description": f"有 {deadline_today} 个任务今天或已经到期。",
            "severity": 5,
        })

    if deep_work_count > 3:
        risks.append({
            "risk_type": "energy_drain",
            "description": f"深度工作块 ({deep_work_count}) 超过推荐上限 (3)。",
            "severity": 3,
        })

    # Check for repeatedly deferred tasks
    chronic_deferrals = [t for t in tasks if t.get("defer_count", 0) >= 3]
    if chronic_deferrals:
        names = ", ".join(t["title"] for t in chronic_deferrals[:3])
        risks.append({
            "risk_type": "chronic_deferral",
            "description": f"任务被反复推迟: {names}。考虑拆分或放弃。",
            "severity": 3,
        })

    return risks
