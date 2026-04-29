"""Review service — processes nightly reviews and generates analysis.

The review loop is the soul of LifeOps Agent. Without it,
the system is just a fancy todo list generator.
"""

import json
import uuid
from datetime import datetime

from sqlmodel import select

from backend.app.database import get_session
from backend.app.models.daily_plan import DailyPlan
from backend.app.models.review import DailyReview
from backend.app.models.task import Task
from backend.app.schemas.review_schema import (
    DailyReviewInput,
    DailyReviewOutput,
    TaskCompletion,
)


class ReviewService:
    """Processes daily reviews and generates actionable analysis."""

    def submit_review(self, review_input: DailyReviewInput) -> DailyReviewOutput:
        """Process a daily review submission.

        Steps:
        1. Calculate completion rate
        2. Update task actual_minutes where provided
        3. Analyze failure reasons
        4. Calculate estimation errors
        5. Generate lessons and adjustments
        6. Persist review to DB
        """
        completions = review_input.task_completions
        total = len(completions)
        completed = sum(1 for tc in completions if tc.completed)
        completion_rate = completed / total if total > 0 else 0.0

        # --- Update tasks with actual data ---
        estimation_errors = []
        with get_session() as session:
            for tc in completions:
                task = session.get(Task, tc.task_id)
                if task:
                    if tc.completed:
                        task.status = "done"
                    if tc.actual_minutes is not None:
                        task.actual_minutes = tc.actual_minutes
                        # Track estimation error
                        if task.estimated_minutes:
                            delta = tc.actual_minutes - task.estimated_minutes
                            pct = (delta / task.estimated_minutes) * 100
                            estimation_errors.append({
                                "task_id": tc.task_id,
                                "title": task.title,
                                "estimated": task.estimated_minutes,
                                "actual": tc.actual_minutes,
                                "delta_minutes": delta,
                                "delta_percent": round(pct, 1),
                            })
                    task.updated_at = datetime.now().isoformat()
                    session.add(task)
            session.commit()

        # --- Analyze failure reasons ---
        failure_distribution: dict[str, int] = {}
        for tc in completions:
            if not tc.completed and tc.failure_reason:
                reason = tc.failure_reason.value
                failure_distribution[reason] = failure_distribution.get(reason, 0) + 1

        main_failure = max(failure_distribution, key=failure_distribution.get) if failure_distribution else None

        # --- Generate lessons ---
        lessons = self._generate_lessons(
            completion_rate, estimation_errors, failure_distribution, review_input
        )

        # --- Generate adjustment suggestions ---
        adjustments = self._generate_adjustments(
            completion_rate, estimation_errors, failure_distribution, review_input
        )

        # --- Build output ---
        output = DailyReviewOutput(
            date=review_input.date,
            completion_rate=round(completion_rate, 2),
            total_planned_tasks=total,
            total_completed_tasks=completed,
            estimation_errors=estimation_errors,
            failure_reasons_distribution=failure_distribution,
            main_failure_reason=main_failure,
            lessons=lessons,
            tomorrow_adjustments=adjustments,
        )

        # --- Persist to DB ---
        review = DailyReview(
            id=f"review_{uuid.uuid4().hex[:8]}",
            date=review_input.date,
            plan_id=review_input.plan_id,
            completion_rate=output.completion_rate,
            energy_level=review_input.energy_level,
            main_failure_reason=main_failure,
            review_text=review_input.overall_notes,
            extracted_lessons_json=json.dumps(lessons, ensure_ascii=False),
            adjustment_suggestions=json.dumps(adjustments, ensure_ascii=False),
        )
        with get_session() as session:
            session.add(review)
            session.commit()

        return output

    def get_yesterday_review(self, date: str) -> dict | None:
        """Get the most recent review before the given date.

        Returns a dict suitable for feeding into the planning service.
        """
        with get_session() as session:
            query = (
                select(DailyReview)
                .where(DailyReview.date < date)
                .order_by(DailyReview.date.desc())  # type: ignore
            )
            review = session.exec(query).first()
            if not review:
                return None

            lessons = []
            if review.extracted_lessons_json:
                try:
                    lessons = json.loads(review.extracted_lessons_json)
                except json.JSONDecodeError:
                    pass

            adjustments = []
            if review.adjustment_suggestions:
                try:
                    adjustments = json.loads(review.adjustment_suggestions)
                except json.JSONDecodeError:
                    pass

            return {
                "date": review.date,
                "completion_rate": review.completion_rate,
                "energy_level": review.energy_level,
                "main_failure_reason": review.main_failure_reason,
                "lessons": lessons,
                "adjustments": adjustments,
                "notes": review.review_text,
            }

    def list_reviews(self, limit: int = 7) -> list[dict]:
        """List recent reviews."""
        with get_session() as session:
            query = (
                select(DailyReview)
                .order_by(DailyReview.date.desc())  # type: ignore
                .limit(limit)
            )
            reviews = session.exec(query).all()
            return [
                {
                    "id": r.id,
                    "date": r.date,
                    "completion_rate": r.completion_rate,
                    "energy_level": r.energy_level,
                    "main_failure_reason": r.main_failure_reason,
                    "review_text": r.review_text,
                }
                for r in reviews
            ]

    def _generate_lessons(
        self,
        completion_rate: float,
        estimation_errors: list[dict],
        failure_dist: dict[str, int],
        review_input: DailyReviewInput,
    ) -> list[str]:
        """Generate actionable lessons from review data. Rule-based, no LLM."""
        lessons = []

        # Completion rate analysis
        if completion_rate < 0.5:
            lessons.append(
                f"完成率仅 {completion_rate:.0%}。明天应减少计划任务数量，优先保证核心任务。"
            )
        elif completion_rate < 0.75:
            lessons.append(
                f"完成率 {completion_rate:.0%}，有改善空间。检查是否存在过度规划。"
            )

        # Estimation errors
        overestimates = [e for e in estimation_errors if e["delta_percent"] > 30]
        if overestimates:
            worst = max(overestimates, key=lambda e: e["delta_percent"])
            lessons.append(
                f"任务「{worst['title']}」实际用时比预估多 {worst['delta_percent']:.0f}%"
                f"（预估 {worst['estimated']}min，实际 {worst['actual']}min）。"
                "同类任务估时应上调。"
            )

        # Failure pattern analysis
        if failure_dist.get("distraction", 0) >= 2:
            apps = ", ".join(review_input.distraction_apps) if review_input.distraction_apps else "未记录"
            lessons.append(f"多次因分心导致失败。干扰源：{apps}。考虑使用屏幕时间限制。")

        if failure_dist.get("low_energy", 0) >= 2:
            lessons.append("多次因精力不足失败。检查是否在低精力时段安排了深度工作。")

        if failure_dist.get("overplanning", 0) >= 1:
            lessons.append("过度规划导致失败。明天应减少 deep work 块数或缩短每块时间。")

        if failure_dist.get("task_too_vague", 0) >= 1:
            lessons.append("有任务因定义不清而失败。下次排计划时先拆分大任务。")

        # Energy
        if review_input.energy_level <= 2:
            lessons.append("今日精力很低。如果连续低精力，考虑调整作息或增加休息。")

        return lessons

    def _generate_adjustments(
        self,
        completion_rate: float,
        estimation_errors: list[dict],
        failure_dist: dict[str, int],
        review_input: DailyReviewInput,
    ) -> list[str]:
        """Generate specific adjustment suggestions for tomorrow."""
        adjustments = []

        if completion_rate < 0.5:
            adjustments.append("明天最多安排 2 个核心任务。")
            adjustments.append("减少 deep work 块到 2 个以内。")

        if any(e["delta_percent"] > 50 for e in estimation_errors):
            adjustments.append("对数学/编程类任务的估时上调 50%。")

        if failure_dist.get("distraction", 0) >= 1:
            adjustments.append("明天开始工作前先关闭社交/视频 App。")

        if failure_dist.get("low_energy", 0) >= 1:
            adjustments.append("深度工作安排在下午 14:00-17:00 精力高峰期。")

        if review_input.energy_level <= 2:
            adjustments.append("明天安排一个轻松任务作为开场，避免冷启动困难。")

        if not adjustments:
            adjustments.append("保持当前节奏，继续执行。")

        return adjustments
