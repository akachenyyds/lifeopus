"""Service for recording mood/state signals and converting them to planning overrides."""

import uuid
from datetime import datetime

from sqlmodel import Session, select

from backend.app.models.daily_state_signal import DailyStateSignal
from backend.app.database import get_engine


class DailyStateService:
    """Stores low-friction mood signals and adapts planning constraints."""

    _LOW_ENERGY_MOODS = {"tired", "frustrated", "anxious"}

    def record_signal(
        self,
        *,
        source: str,
        raw_text: str,
        mood_label: str | None,
        energy_level: int | None,
        stress_level: int | None,
        date: str | None = None,
    ) -> DailyStateSignal:
        """Persist a daily state signal."""
        signal_date = date or datetime.now().strftime("%Y-%m-%d")
        signal = DailyStateSignal(
            id=f"state_{uuid.uuid4().hex[:10]}",
            date=signal_date,
            source=source,
            mood_label=mood_label,
            energy_level=energy_level,
            stress_level=stress_level,
            raw_text=raw_text,
        )
        with Session(get_engine()) as session:
            session.add(signal)
            session.commit()
            session.refresh(signal)
        return signal

    def get_signals_for_date(self, date: str) -> list[DailyStateSignal]:
        """Fetch all recorded state signals for a date."""
        with Session(get_engine()) as session:
            statement = (
                select(DailyStateSignal)
                .where(DailyStateSignal.date == date)
                .order_by(DailyStateSignal.created_at.desc())  # type: ignore[arg-type]
            )
            return list(session.exec(statement).all())

    def get_planning_overrides(self, date: str, base_prefs: dict | None = None) -> dict:
        """Derive planning overrides from the day's mood and energy signals."""
        signals = self.get_signals_for_date(date)
        if not signals:
            return {}

        prefs = base_prefs or {}
        base_ratio = float(prefs.get("planning_capacity_ratio", 0.75))
        base_deep_work = int(prefs.get("max_deep_work_blocks", 3))

        min_energy = min(
            (signal.energy_level for signal in signals if signal.energy_level is not None),
            default=None,
        )
        max_stress = max(
            (signal.stress_level for signal in signals if signal.stress_level is not None),
            default=None,
        )
        low_energy_count = sum(
            1
            for signal in signals
            if (signal.mood_label in self._LOW_ENERGY_MOODS)
            or (signal.energy_level is not None and signal.energy_level <= 2)
        )

        capacity_ratio = base_ratio
        max_deep_work = base_deep_work

        if min_energy is not None:
            if min_energy <= 1:
                capacity_ratio = min(capacity_ratio, 0.35)
                max_deep_work = min(max_deep_work, 0)
            elif min_energy == 2:
                capacity_ratio = min(capacity_ratio, 0.5)
                max_deep_work = min(max_deep_work, 1)
            elif min_energy == 3:
                capacity_ratio = min(capacity_ratio, 0.65)
                max_deep_work = min(max_deep_work, 2)

        if max_stress is not None:
            if max_stress >= 5:
                capacity_ratio = min(capacity_ratio, 0.35)
                max_deep_work = min(max_deep_work, 0)
            elif max_stress >= 4:
                capacity_ratio = min(capacity_ratio, 0.55)
                max_deep_work = min(max_deep_work, 1)

        if low_energy_count >= 2:
            capacity_ratio = min(capacity_ratio, 0.45)
            max_deep_work = min(max_deep_work, 1)

        latest = signals[0]
        summary_bits = []
        if latest.mood_label:
            summary_bits.append(f"mood={latest.mood_label}")
        if latest.energy_level is not None:
            summary_bits.append(f"energy={latest.energy_level}/5")
        if latest.stress_level is not None:
            summary_bits.append(f"stress={latest.stress_level}/5")

        return {
            "planning_capacity_ratio": capacity_ratio,
            "max_deep_work_blocks": max_deep_work,
            "daily_state_note": ", ".join(summary_bits) if summary_bits else "state signal recorded",
        }
