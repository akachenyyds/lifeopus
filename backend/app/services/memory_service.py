"""Unified memory layer — builds structured context from all data sources.

Replaces ad-hoc string concatenation in conversation_service with
statistics-driven, relevance-filtered context assembly.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlmodel import Session, select

from backend.app.database import get_engine
from backend.app.models.auto_reflection import AutoReflection
from backend.app.models.daily_state_signal import DailyStateSignal
from backend.app.models.review import DailyReview
from backend.app.models.task import Task
from backend.app.models.user_model_snapshot import UserModelSnapshot

logger = logging.getLogger(__name__)


# ── Data classes ─────────────────────────────────────────────


@dataclass
class ExecutionStats:
    """Aggregated execution statistics over a time window."""

    window_days: int = 7
    completion_rate: float = 0.0
    total_planned: int = 0
    total_completed: int = 0
    avg_overrun_pct: float = 0.0
    tasks_with_actuals: int = 0
    chronic_defer_tasks: list[dict] = field(default_factory=list)
    total_deferrals: int = 0
    top_failure_reasons: dict[str, int] = field(default_factory=dict)
    main_failure_reason: str | None = None


@dataclass
class EnergyProfile:
    """Energy and mood patterns over a time window."""

    avg_energy_level: float | None = None
    low_energy_slots: list[str] = field(default_factory=list)
    recent_moods: list[str] = field(default_factory=list)
    fatigue_signals: int = 0  # count of "累" / "疲惫" in reflections


@dataclass
class UserModel:
    """Dynamic user model combining execution stats and energy profile."""

    date: str = ""
    execution: ExecutionStats = field(default_factory=ExecutionStats)
    energy: EnergyProfile = field(default_factory=EnergyProfile)
    reflection_keywords: list[str] = field(default_factory=list)

    def to_prompt_block(self) -> str:
        """Format as a prompt-ready text block."""
        lines = ["## 最近执行画像（数据驱动）"]

        # Completion
        rate_pct = f"{self.execution.completion_rate:.0%}"
        lines.append(f"- 最近 {self.execution.window_days} 天完成率: {rate_pct}"
                     f"（{self.execution.total_completed}/{self.execution.total_planned}）")

        # Estimation accuracy
        if self.execution.tasks_with_actuals > 0:
            sign = "+" if self.execution.avg_overrun_pct > 0 else ""
            lines.append(
                f"- 估时偏差均值: {sign}{self.execution.avg_overrun_pct:.0f}%"
                f"（基于 {self.execution.tasks_with_actuals} 个有实际用时的任务）"
            )
            if self.execution.avg_overrun_pct > 30:
                lines.append("  ⚠️ 估时严重偏低，建议上调 30-50%")
        else:
            lines.append("- 估时偏差: 暂无数据（没有记录实际用时的任务）")

        # Chronic deferrals
        if self.execution.chronic_defer_tasks:
            names = "、".join(t["title"] for t in self.execution.chronic_defer_tasks[:3])
            lines.append(f"- 反复推迟的任务: {names}")
            lines.append("  ⚠️ 考虑拆分、降级或直接放弃")

        # Failure patterns
        if self.execution.main_failure_reason:
            lines.append(f"- 主要失败原因: {self.execution.main_failure_reason}")

        # Energy
        if self.energy.avg_energy_level is not None:
            level = self.energy.avg_energy_level
            label = "较低" if level <= 2.5 else "中等" if level <= 3.5 else "良好"
            lines.append(f"- 平均精力水平: {level:.1f}/5（{label}）")

        if self.energy.fatigue_signals > 0:
            lines.append(
                f"- 最近反馈中出现 {self.energy.fatigue_signals} 次疲劳/状态差信号"
                "，建议降低任务强度"
            )

        # Reflection keywords
        if self.reflection_keywords:
            lines.append(f"- 反馈高频词: {'、'.join(self.reflection_keywords[:5])}")

        # Actionable guidance
        lines.append("")
        if self.execution.completion_rate < 0.5:
            lines.append("→ 近期完成率过低，今天最多安排 2 个核心任务，其余砍掉。")
        elif self.execution.completion_rate < 0.7:
            lines.append("→ 完成率偏低，今天适当缩减规划量，优先保 DDL 和专业课。")
        elif self.execution.completion_rate >= 0.85:
            lines.append("→ 近期执行状态不错，可维持当前节奏。")

        return "\n".join(lines)


# ── MemoryService ────────────────────────────────────────────


class MemoryService:
    """Unified memory layer that aggregates signals across all data sources."""

    def get_user_model(self, window_days: int = 7) -> UserModel:
        """Build a dynamic user model from the last N days of data."""
        today = datetime.now().strftime("%Y-%m-%d")
        execution = self.get_execution_stats(window_days)
        energy = self._get_energy_profile(window_days)
        keywords = self._extract_reflection_keywords(window_days)

        return UserModel(
            date=today,
            execution=execution,
            energy=energy,
            reflection_keywords=keywords,
        )

    def get_execution_stats(self, window_days: int = 7) -> ExecutionStats:
        """Aggregate task execution statistics from the DB."""
        cutoff = (datetime.now() - timedelta(days=window_days)).isoformat()
        stats = ExecutionStats(window_days=window_days)

        with Session(get_engine()) as session:
            # ── Tasks created or updated in window ──
            all_tasks = list(session.exec(
                select(Task).where(Task.created_at >= cutoff)
            ).all())

            active_statuses = {"todo", "in_progress", "done", "cancelled"}
            relevant = [t for t in all_tasks if t.status in active_statuses]

            stats.total_planned = len(relevant)
            stats.total_completed = sum(1 for t in relevant if t.status == "done")
            stats.completion_rate = (
                stats.total_completed / stats.total_planned
                if stats.total_planned > 0 else 0.0
            )

            # ── Estimation accuracy ──
            overruns: list[float] = []
            for t in relevant:
                if t.estimated_minutes and t.actual_minutes and t.estimated_minutes > 0:
                    pct = ((t.actual_minutes - t.estimated_minutes) / t.estimated_minutes) * 100
                    overruns.append(pct)

            stats.tasks_with_actuals = len(overruns)
            stats.avg_overrun_pct = sum(overruns) / len(overruns) if overruns else 0.0

            # ── Chronic deferrals ──
            deferred = [
                t for t in session.exec(select(Task)).all()
                if t.defer_count >= 3 and t.status in ("todo", "in_progress")
            ]
            stats.chronic_defer_tasks = [
                {"id": t.id, "title": t.title, "defer_count": t.defer_count}
                for t in sorted(deferred, key=lambda x: x.defer_count, reverse=True)[:5]
            ]
            stats.total_deferrals = sum(t.defer_count for t in deferred)

            # ── Failure reasons from reviews ──
            reviews = list(session.exec(
                select(DailyReview).where(DailyReview.date >= cutoff[:10])
            ).all())

            reason_counter: Counter[str] = Counter()
            for review in reviews:
                if review.main_failure_reason:
                    reason_counter[review.main_failure_reason] += 1

            stats.top_failure_reasons = dict(reason_counter.most_common(5))
            if reason_counter:
                stats.main_failure_reason = reason_counter.most_common(1)[0][0]

        return stats

    def _get_energy_profile(self, window_days: int = 7) -> EnergyProfile:
        """Aggregate energy and mood signals."""
        cutoff = (datetime.now() - timedelta(days=window_days)).isoformat()
        profile = EnergyProfile()

        with Session(get_engine()) as session:
            signals = list(session.exec(
                select(DailyStateSignal).where(DailyStateSignal.created_at >= cutoff)
            ).all())

            energy_levels = [
                s.energy_level for s in signals
                if s.energy_level is not None
            ]
            if energy_levels:
                profile.avg_energy_level = sum(energy_levels) / len(energy_levels)

            profile.recent_moods = [
                s.mood_label for s in signals
                if s.mood_label
            ]

            # Detect low-energy time slots from task performance
            # (tasks started in certain slots that consistently fail)
            low_slots: set[str] = set()
            for s in signals:
                if s.energy_level is not None and s.energy_level <= 2:
                    # Rough time slot from creation time
                    try:
                        hour = int(s.created_at[11:13])
                        if hour < 12:
                            low_slots.add("上午")
                        elif hour < 18:
                            low_slots.add("下午")
                        else:
                            low_slots.add("晚上")
                    except (ValueError, IndexError):
                        pass
            profile.low_energy_slots = sorted(low_slots)

        # Count fatigue signals in reflections
        profile.fatigue_signals = self._count_fatigue_signals(window_days)

        return profile

    def _extract_reflection_keywords(self, window_days: int = 7) -> list[str]:
        """Extract high-frequency keywords from recent reflection responses."""
        cutoff = (datetime.now() - timedelta(days=window_days)).isoformat()
        fatigue_tokens = {"累", "疲惫", "困", "状态差", "没精神"}
        block_tokens = {"卡", "卡住", "没做完", "来不及", "拖延", "拖了"}
        positive_tokens = {"顺利", "完成了", "不错", "效率高", "状态好"}

        keyword_counter: Counter[str] = Counter()

        with Session(get_engine()) as session:
            reflections = list(session.exec(
                select(AutoReflection)
                .where(AutoReflection.answered_at.is_not(None))
                .where(AutoReflection.created_at >= cutoff)
            ).all())

            for r in reflections:
                text = r.response_text or ""
                for token in fatigue_tokens:
                    if token in text:
                        keyword_counter[token] += 1
                for token in block_tokens:
                    if token in text:
                        keyword_counter[token] += 1
                for token in positive_tokens:
                    if token in text:
                        keyword_counter[token] += 1

        return [kw for kw, _ in keyword_counter.most_common(8)]

    def _count_fatigue_signals(self, window_days: int = 7) -> int:
        """Count fatigue-related tokens in recent reflections."""
        cutoff = (datetime.now() - timedelta(days=window_days)).isoformat()
        fatigue_tokens = {"累", "疲惫", "困", "状态差", "没精神", "很困", "好累"}
        count = 0

        with Session(get_engine()) as session:
            reflections = list(session.exec(
                select(AutoReflection)
                .where(AutoReflection.answered_at.is_not(None))
                .where(AutoReflection.created_at >= cutoff)
            ).all())

            for r in reflections:
                text = r.response_text or ""
                if any(token in text for token in fatigue_tokens):
                    count += 1

        return count

    def save_snapshot(self, model: UserModel) -> UserModelSnapshot:
        """Persist a UserModel as a snapshot for historical tracking."""
        snapshot = UserModelSnapshot(
            id=f"umodel_{uuid.uuid4().hex[:10]}",
            date=model.date,
            window_days=model.execution.window_days,
            completion_rate=model.execution.completion_rate,
            total_planned=model.execution.total_planned,
            total_completed=model.execution.total_completed,
            avg_overrun_pct=model.execution.avg_overrun_pct,
            tasks_with_actuals=model.execution.tasks_with_actuals,
            chronic_defer_task_ids=json.dumps(
                [t["id"] for t in model.execution.chronic_defer_tasks]
            ),
            total_deferrals=model.execution.total_deferrals,
            low_energy_slots=json.dumps(model.energy.low_energy_slots),
            avg_energy_level=model.energy.avg_energy_level,
            top_failure_reasons=json.dumps(
                model.execution.top_failure_reasons, ensure_ascii=False
            ),
            main_failure_reason=model.execution.main_failure_reason,
            reflection_keywords=json.dumps(
                model.reflection_keywords, ensure_ascii=False
            ),
        )

        with Session(get_engine()) as session:
            session.add(snapshot)
            session.commit()
            session.refresh(snapshot)

        logger.info(
            "Saved user model snapshot for %s: completion=%.0f%%, overrun=%.0f%%",
            model.date,
            model.execution.completion_rate * 100,
            model.execution.avg_overrun_pct,
        )
        return snapshot


# ── Singleton ────────────────────────────────────────────────

_memory_service: MemoryService | None = None


def get_memory_service() -> MemoryService:
    """Get or create the MemoryService singleton."""
    global _memory_service
    if _memory_service is None:
        _memory_service = MemoryService()
    return _memory_service
