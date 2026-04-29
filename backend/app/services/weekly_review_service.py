"""Weekly Review service.

Aggregates daily reviews over 7 days and generates a brutal, honest weekly report.
This is NOT a feel-good summary — it identifies real patterns and failures.
"""

import json
import uuid
from datetime import datetime, timedelta

from sqlmodel import select

from backend.app.database import get_session
from backend.app.models.review import DailyReview
from backend.app.models.task import Task
from backend.app.services.markdown_export import _now_str


class WeeklyReviewService:
    """Generates weekly execution reports from aggregated daily data."""

    def generate_weekly_review(self, week_end_date: str) -> dict:
        """Generate a weekly review report.

        Args:
            week_end_date: The Sunday (or end) of the week, YYYY-MM-DD.

        Returns:
            Structured weekly review dict.
        """
        end = datetime.fromisoformat(week_end_date)
        start = end - timedelta(days=6)
        start_str = start.strftime("%Y-%m-%d")
        end_str = end.strftime("%Y-%m-%d")

        # Fetch daily reviews for the week
        with get_session() as session:
            query = select(DailyReview).where(
                DailyReview.date >= start_str,
                DailyReview.date <= end_str,
            ).order_by(DailyReview.date)  # type: ignore
            reviews = list(session.exec(query).all())

        # Fetch completed tasks for the week (bounded both sides)
        with get_session() as session:
            query = select(Task).where(
                Task.updated_at >= f"{start_str}T00:00:00",
                Task.updated_at <= f"{end_str}T23:59:59",
                Task.status == "done",
            )
            completed_tasks = list(session.exec(query).all())

        # --- Aggregate metrics ---
        total_days = len(reviews)
        if total_days == 0:
            return self._empty_report(start_str, end_str, completed_tasks=completed_tasks)

        completion_rates = [r.completion_rate for r in reviews if r.completion_rate is not None]
        avg_completion = sum(completion_rates) / len(completion_rates) if completion_rates else 0

        energy_levels = [r.energy_level for r in reviews if r.energy_level is not None]
        avg_energy = sum(energy_levels) / len(energy_levels) if energy_levels else 0

        # Failure reason aggregation
        failure_counts: dict[str, int] = {}
        for r in reviews:
            if r.main_failure_reason:
                failure_counts[r.main_failure_reason] = (
                    failure_counts.get(r.main_failure_reason, 0) + 1
                )

        # Estimation error analysis from completed tasks
        estimation_errors = []
        for t in completed_tasks:
            if t.estimated_minutes and t.actual_minutes:
                delta = t.actual_minutes - t.estimated_minutes
                pct = (delta / t.estimated_minutes) * 100
                estimation_errors.append({
                    "task_id": t.id,
                    "title": t.title,
                    "project": t.project,
                    "energy_type": t.energy_type,
                    "estimated": t.estimated_minutes,
                    "actual": t.actual_minutes,
                    "delta_percent": round(pct, 1),
                })

        # Worst estimation errors
        overestimates = sorted(
            [e for e in estimation_errors if e["delta_percent"] > 0],
            key=lambda e: e["delta_percent"],
            reverse=True,
        )

        # Per-energy-type estimation accuracy
        energy_errors: dict[str, list[float]] = {}
        for e in estimation_errors:
            etype = e.get("energy_type", "unknown")
            if etype not in energy_errors:
                energy_errors[etype] = []
            energy_errors[etype].append(e["delta_percent"])

        avg_errors_by_energy = {
            k: round(sum(v) / len(v), 1)
            for k, v in energy_errors.items()
            if v
        }

        # Find worst day
        worst_day = None
        if completion_rates:
            min_rate = min(completion_rates)
            for r in reviews:
                if r.completion_rate == min_rate:
                    worst_day = {"date": r.date, "completion_rate": min_rate}
                    break

        # --- Generate report ---
        report = {
            "week_start": start_str,
            "week_end": end_str,
            "days_with_reviews": total_days,
            "total_tasks_completed": len(completed_tasks),
            "avg_completion_rate": round(avg_completion, 2),
            "avg_energy_level": round(avg_energy, 1),
            "failure_reasons": failure_counts,
            "most_common_failure": (
                max(failure_counts, key=failure_counts.get) if failure_counts else None
            ),
            "worst_day": worst_day,
            "estimation_accuracy": {
                "total_tasks_with_data": len(estimation_errors),
                "worst_overestimates": overestimates[:5],
                "avg_error_by_energy_type": avg_errors_by_energy,
            },
            "daily_completion_rates": [
                {"date": r.date, "rate": r.completion_rate} for r in reviews
            ],
            "insights": self._generate_insights(
                avg_completion, failure_counts, overestimates,
                avg_errors_by_energy, avg_energy, worst_day,
            ),
            "next_week_suggestions": self._generate_suggestions(
                avg_completion, failure_counts, overestimates,
                avg_errors_by_energy, avg_energy,
            ),
            "generated_at": _now_str(),
        }

        return report

    def _generate_insights(
        self,
        avg_completion: float,
        failure_counts: dict[str, int],
        overestimates: list[dict],
        energy_errors: dict[str, float],
        avg_energy: float,
        worst_day: dict | None,
    ) -> list[str]:
        """Generate honest, specific insights. No sugarcoating."""
        insights = []

        # Completion analysis
        if avg_completion < 0.4:
            insights.append(
                f"本周平均完成率 {avg_completion:.0%}，严重偏低。"
                "主要问题不是任务太多，而是计划与执行脱节。需要大幅削减每日任务量。"
            )
        elif avg_completion < 0.6:
            insights.append(
                f"本周平均完成率 {avg_completion:.0%}。"
                "计划完成率不到六成，说明系统性地高估了自己的执行力。"
            )
        elif avg_completion < 0.8:
            insights.append(f"本周完成率 {avg_completion:.0%}，尚可但有提升空间。")
        else:
            insights.append(f"本周完成率 {avg_completion:.0%}，执行力优秀。")

        # Failure patterns
        total_failures = sum(failure_counts.values())
        if failure_counts.get("distraction", 0) / max(total_failures, 1) > 0.3:
            insights.append(
                f"分心是最大杀手（占失败原因的 "
                f"{failure_counts['distraction']}/{total_failures}）。"
                "这不是意志力问题，是环境设计问题。"
            )

        if failure_counts.get("overplanning", 0) >= 2:
            insights.append(
                "过度规划出现多次。你在计划时的乐观程度远超实际执行能力。"
            )

        if failure_counts.get("low_energy", 0) >= 2:
            insights.append(
                "精力不足频繁出现。检查是否在错误的时段安排了深度工作。"
            )

        # Estimation accuracy
        if overestimates and overestimates[0]["delta_percent"] > 50:
            worst = overestimates[0]
            insights.append(
                f"最严重的估时偏差：「{worst['title']}」"
                f"低估 {worst['delta_percent']:.0f}%。"
            )

        # Energy type analysis
        if energy_errors.get("deep_work", 0) > 30:
            insights.append(
                f"深度工作任务平均低估 {energy_errors['deep_work']:.0f}%。"
                "这类任务的估时需要系统性上调。"
            )

        # Worst day
        if worst_day and worst_day["completion_rate"] is not None:
            if worst_day["completion_rate"] < 0.3:
                insights.append(
                    f"最差的一天是 {worst_day['date']}，完成率仅 "
                    f"{worst_day['completion_rate']:.0%}。需要分析当天发生了什么。"
                )

        return insights

    def _generate_suggestions(
        self,
        avg_completion: float,
        failure_counts: dict[str, int],
        overestimates: list[dict],
        energy_errors: dict[str, float],
        avg_energy: float,
    ) -> list[str]:
        """Generate specific, actionable suggestions for next week."""
        suggestions = []

        if avg_completion < 0.5:
            suggestions.append("每天最多安排 2 个核心任务，不要超过 3 个。")
            suggestions.append("把 deep work 块数限制从 3 降到 2。")

        if failure_counts.get("distraction", 0) >= 2:
            suggestions.append("工作时段强制使用专注模式/屏幕时间限制。")
            suggestions.append("每次 deep work 前关闭所有社交和视频 App。")

        if energy_errors.get("deep_work", 0) > 30:
            suggestions.append("所有深度工作任务的估时上调 40%。")

        if failure_counts.get("overplanning", 0) >= 2:
            suggestions.append("计划容量从 75% 降到 60%。")

        if avg_energy < 2.5:
            suggestions.append("连续低精力，考虑调整作息或增加运动。")
            suggestions.append("把最重要的任务安排在精力高峰时段。")

        if failure_counts.get("task_too_vague", 0) >= 1:
            suggestions.append("大任务必须在计划阶段拆分成 30-120 分钟的子任务。")

        if not suggestions:
            suggestions.append("保持当前节奏，继续执行。可以尝试挑战更多任务。")

        return suggestions

    def _empty_report(self, start: str, end: str, *, completed_tasks: list | None = None) -> dict:
        """Return a minimal report when no review data exists.

        Still reports completed tasks even without daily reviews, so the
        'did work but forgot to review' scenario doesn't zero out the count.
        """
        task_count = len(completed_tasks) if completed_tasks else 0
        insight = (
            f"本周没有复盘数据，但仍完成了 {task_count} 个任务。开始每天提交复盘才能获得完整分析。"
            if task_count > 0
            else "本周没有复盘数据。开始每天提交复盘才能获得有用分析。"
        )
        return {
            "week_start": start,
            "week_end": end,
            "days_with_reviews": 0,
            "total_tasks_completed": task_count,
            "avg_completion_rate": 0,
            "avg_energy_level": 0,
            "failure_reasons": {},
            "most_common_failure": None,
            "worst_day": None,
            "estimation_accuracy": {},
            "daily_completion_rates": [],
            "insights": [insight],
            "next_week_suggestions": ["从明天开始每天提交复盘。"],
            "generated_at": _now_str(),
        }

    def export_weekly_markdown(self, report: dict) -> str:
        """Export weekly review to Markdown format."""
        from pathlib import Path
        from backend.app.config import settings

        lines = [
            f"# 📊 Weekly Review — {report['week_start']} to {report['week_end']}",
            "",
            f"**Generated at:** {report['generated_at']}",
            "",
            "---",
            "",
            "## 📈 Overview",
            "",
            f"- **Days with reviews:** {report['days_with_reviews']}/7",
            f"- **Tasks completed:** {report['total_tasks_completed']}",
            f"- **Avg completion rate:** {report['avg_completion_rate']:.0%}",
            f"- **Avg energy level:** {report['avg_energy_level']:.1f}/5",
            f"- **Most common failure:** {report.get('most_common_failure', 'N/A')}",
            "",
        ]

        # Daily rates
        rates = report.get("daily_completion_rates", [])
        if rates:
            lines.append("## 📅 Daily Completion Rates")
            lines.append("")
            lines.append("| Date | Rate |")
            lines.append("|------|------|")
            for r in rates:
                rate_val = r.get("rate")
                rate_str = f"{rate_val:.0%}" if rate_val is not None else "N/A"
                bar = "█" * int((rate_val or 0) * 10)
                lines.append(f"| {r['date']} | {rate_str} {bar} |")
            lines.append("")

        # Estimation accuracy
        est = report.get("estimation_accuracy", {})
        worst = est.get("worst_overestimates", [])
        if worst:
            lines.append("## ⏱️ Worst Estimation Errors")
            lines.append("")
            lines.append("| Task | Estimated | Actual | Error |")
            lines.append("|------|-----------|--------|-------|")
            for w in worst[:5]:
                lines.append(
                    f"| {w['title']} | {w['estimated']}min | {w['actual']}min "
                    f"| +{w['delta_percent']:.0f}% |"
                )
            lines.append("")

        energy_avg = est.get("avg_error_by_energy_type", {})
        if energy_avg:
            lines.append("## 🔋 Avg Error by Energy Type")
            lines.append("")
            for etype, err in energy_avg.items():
                direction = "↑" if err > 0 else "↓"
                lines.append(f"- **{etype}**: {direction}{abs(err):.0f}%")
            lines.append("")

        # Failure reasons
        failures = report.get("failure_reasons", {})
        if failures:
            lines.append("## ❌ Failure Reasons Distribution")
            lines.append("")
            total = sum(failures.values())
            for reason, count in sorted(failures.items(), key=lambda x: -x[1]):
                pct = count / total * 100
                bar = "█" * int(pct / 5)
                lines.append(f"- **{reason}**: {count} ({pct:.0f}%) {bar}")
            lines.append("")

        # Insights (brutal)
        insights = report.get("insights", [])
        if insights:
            lines.append("## 🔍 Insights")
            lines.append("")
            for ins in insights:
                lines.append(f"> {ins}")
                lines.append("")

        # Suggestions
        suggestions = report.get("next_week_suggestions", [])
        if suggestions:
            lines.append("## 🎯 Next Week Suggestions")
            lines.append("")
            for s in suggestions:
                lines.append(f"- {s}")
            lines.append("")

        content = "\n".join(lines)

        # Save
        save_dir = settings.markdown_logs_dir
        save_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{report['week_start']}_to_{report['week_end']}_weekly_review.md"
        filepath = save_dir / filename
        filepath.write_text(content, encoding="utf-8")

        return content
