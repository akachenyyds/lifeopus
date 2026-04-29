"""MCP tools for LifeOps reviews and reflections."""

from __future__ import annotations

import uuid
from typing import Optional

from mcp.server.fastmcp import FastMCP
from sqlmodel import select

from backend.app.database import get_session
from backend.app.models.review import DailyReview
from backend.app.models.task import Task


def register(mcp: FastMCP) -> None:
    """Register review tools."""

    @mcp.tool()
    def reviews_submit(
        date: str,
        energy_level: Optional[int] = None,
        main_failure_reason: Optional[str] = None,
        review_text: Optional[str] = None,
    ) -> str:
        """Save a lightweight daily review from Hermes."""
        task_stats = _task_stats_for_date(date)
        review = DailyReview(
            id=f"review_{uuid.uuid4().hex[:8]}",
            date=date,
            completion_rate=task_stats["completion_rate"],
            energy_level=energy_level,
            main_failure_reason=main_failure_reason,
            review_text=review_text,
        )
        with get_session() as session:
            session.add(review)
            session.commit()

        total = task_stats["total"]
        completed = task_stats["completed"]
        return (
            f"Saved review for {date}. "
            f"Completion rate: {completed}/{total} "
            f"({task_stats['completion_rate']:.0%})."
        )

    @mcp.tool()
    def reviews_list(limit: int = 7) -> str:
        """List recent daily reviews."""
        limit = max(1, min(limit, 30))
        with get_session() as session:
            statement = (
                select(DailyReview)
                .order_by(DailyReview.date.desc())  # type: ignore[attr-defined]
                .limit(limit)
            )
            reviews = session.exec(statement).all()

        if not reviews:
            return "No reviews have been saved yet."

        lines = []
        for review in reviews:
            rate = (
                f"{review.completion_rate:.0%}"
                if review.completion_rate is not None
                else "n/a"
            )
            parts = [f"{review.date}", f"completion={rate}"]
            if review.energy_level is not None:
                parts.append(f"energy={review.energy_level}/5")
            if review.main_failure_reason:
                parts.append(f"main_failure={review.main_failure_reason}")
            lines.append(" ".join(parts))
        return f"Recent reviews ({len(reviews)}):\n" + "\n".join(lines)


def _task_stats_for_date(target_date: str) -> dict[str, float | int]:
    with get_session() as session:
        tasks = session.exec(select(Task)).all()

    relevant = []
    for task in tasks:
        due_date = task.due_at[:10] if task.due_at else None
        start_date = task.start_at[:10] if task.start_at else None
        if due_date == target_date or start_date == target_date:
            relevant.append(task)

    total = len(relevant)
    completed = sum(1 for task in relevant if task.status == "done")
    completion_rate = completed / total if total else 0.0
    return {
        "total": total,
        "completed": completed,
        "completion_rate": completion_rate,
    }
