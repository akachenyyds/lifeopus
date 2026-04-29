"""Tests for MemoryService — dynamic user model and execution stats."""

import uuid
from datetime import datetime, timedelta

from sqlmodel import Session

from backend.app.database import get_engine, init_db
from backend.app.models.auto_reflection import AutoReflection
from backend.app.models.daily_state_signal import DailyStateSignal
from backend.app.models.review import DailyReview
from backend.app.models.task import Task
from backend.app.services.memory_service import MemoryService


# Unique tag per test run to avoid cross-test contamination
_RUN_TAG = uuid.uuid4().hex[:6]


def _seed_tasks(session: Session, count: int = 5, done: int = 3, tag: str = "") -> list[Task]:
    """Create test tasks with controllable completion rates."""
    tasks = []
    now = datetime.now()
    for i in range(count):
        status = "done" if i < done else "todo"
        task = Task(
            id=f"mem_{tag}_{uuid.uuid4().hex[:8]}",
            title=f"MemTest {tag} Task {i}",
            status=status,
            importance=3,
            urgency=3,
            estimated_minutes=60,
            actual_minutes=80 if status == "done" and i == 0 else None,
            defer_count=4 if i == count - 1 else 0,
            created_at=now.isoformat(),
            updated_at=now.isoformat(),
        )
        session.add(task)
        tasks.append(task)
    session.commit()
    return tasks


def _cleanup(session: Session, *items):
    """Delete test data."""
    for item in items:
        if isinstance(item, list):
            for obj in item:
                merged = session.merge(obj)
                session.delete(merged)
        else:
            merged = session.merge(item)
            session.delete(merged)
    session.commit()


class TestMemoryServiceExecutionStats:
    """Test execution statistics aggregation."""

    def test_completion_rate_is_plausible(self):
        """With seeded data, completion rate should reflect done/total ratio."""
        init_db()
        svc = MemoryService()
        tag = f"cr_{_RUN_TAG}"
        with Session(get_engine()) as session:
            tasks = _seed_tasks(session, count=10, done=6, tag=tag)
            try:
                stats = svc.get_execution_stats(window_days=7)
                # We seeded 10 tasks with 6 done, but there may be others
                # So just verify the service runs and returns valid data
                assert 0.0 <= stats.completion_rate <= 1.0
                assert stats.total_planned >= 10
                assert stats.total_completed >= 6
            finally:
                _cleanup(session, tasks)

    def test_estimation_overrun_detected(self):
        """Tasks with actual > estimated should produce positive overrun."""
        init_db()
        svc = MemoryService()
        tag = f"ov_{_RUN_TAG}"
        with Session(get_engine()) as session:
            tasks = _seed_tasks(session, count=1, done=1, tag=tag)
            try:
                stats = svc.get_execution_stats(window_days=7)
                # At least 1 task with actuals (our seeded one: 60 est → 80 actual)
                assert stats.tasks_with_actuals >= 1
                assert stats.avg_overrun_pct > 0  # positive means underestimate
            finally:
                _cleanup(session, tasks)

    def test_chronic_deferrals_detected(self):
        """Tasks with defer_count >= 3 should appear in chronic list."""
        init_db()
        svc = MemoryService()
        tag = f"cd_{_RUN_TAG}"
        with Session(get_engine()) as session:
            tasks = _seed_tasks(session, count=5, done=3, tag=tag)
            try:
                stats = svc.get_execution_stats(window_days=7)
                # Last task has defer_count=4
                deferred_ids = {t["id"] for t in stats.chronic_defer_tasks}
                assert tasks[-1].id in deferred_ids
            finally:
                _cleanup(session, tasks)

    def test_service_handles_no_data(self):
        """Service should return valid stats even with shared DB."""
        init_db()
        svc = MemoryService()
        stats = svc.get_execution_stats(window_days=7)
        # Should not crash, completion_rate should be a valid float
        assert isinstance(stats.completion_rate, float)
        assert 0.0 <= stats.completion_rate <= 1.0


class TestMemoryServiceUserModel:
    """Test the full UserModel assembly."""

    def test_user_model_prompt_block_not_empty(self):
        init_db()
        svc = MemoryService()
        model = svc.get_user_model(window_days=7)
        block = model.to_prompt_block()
        assert len(block) > 0

    def test_user_model_with_seeded_data(self):
        init_db()
        svc = MemoryService()
        tag = f"um_{_RUN_TAG}"
        with Session(get_engine()) as session:
            tasks = _seed_tasks(session, count=4, done=1, tag=tag)
            signal = DailyStateSignal(
                id=f"sig_{uuid.uuid4().hex[:8]}",
                date=datetime.now().strftime("%Y-%m-%d"),
                energy_level=2,
                mood_label="tired",
                raw_text="test signal",
            )
            session.add(signal)
            session.commit()

            try:
                model = svc.get_user_model(window_days=7)
                block = model.to_prompt_block()
                # Should contain completion rate info
                assert "完成率" in block or "execution" in block.lower()
                # Energy should be captured
                assert model.energy.avg_energy_level is not None
            finally:
                _cleanup(session, tasks, [signal])


class TestMemoryServiceSnapshot:
    """Test snapshot persistence."""

    def test_save_and_retrieve_snapshot(self):
        init_db()
        svc = MemoryService()
        model = svc.get_user_model(window_days=7)
        snapshot = svc.save_snapshot(model)
        assert snapshot.id.startswith("umodel_")
        assert snapshot.date == model.date

        # Clean up
        with Session(get_engine()) as session:
            from backend.app.models.user_model_snapshot import UserModelSnapshot
            obj = session.get(UserModelSnapshot, snapshot.id)
            if obj:
                session.delete(obj)
                session.commit()
