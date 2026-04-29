"""Regression tests for the Dida connector's local mirror behavior."""

from backend.app.config import settings
from sqlmodel import Session

from backend.app.connectors.dida_task_connector import DidaTaskConnector
from backend.app.database import get_engine
from backend.app.models.task import Task
from backend.app.schemas.task_schema import TaskUpdate


class _FakeDidaClient:
    """Minimal fake Dida client for connector tests."""

    def __init__(
        self,
        sync_due_date: str = "2026-04-28T10:00:00",
        sync_start_date: str | None = None,
        sync_repeat_flag: str | None = None,
        sync_time_zone: str | None = None,
    ):
        self.completed_calls = []
        self.created_calls = []
        self.updated_calls = []
        self.sync_due_date = sync_due_date
        self.sync_start_date = sync_start_date
        self.sync_repeat_flag = sync_repeat_flag
        self.sync_time_zone = sync_time_zone

    def list_projects(self):
        return [{"id": "proj_1", "name": "Study"}]

    def get_project_data(self, project_id: str):
        assert project_id == "proj_1"
        return {
            "tasks": [
                {
                    "id": "task_1",
                    "projectId": "proj_1",
                    "title": "synced task",
                    "content": "",
                    "status": 0,
                    "priority": 3,
                    "startDate": self.sync_start_date,
                    "dueDate": self.sync_due_date,
                    "timeZone": self.sync_time_zone,
                    "repeatFlag": self.sync_repeat_flag,
                    "tags": [],
                }
            ]
        }

    def create_task(self, title, project_id=None, content="", due_date=None, priority=0, tags=None, **kwargs):
        self.created_calls.append(
            {
                "title": title,
                "project_id": project_id,
                "content": content,
                "due_date": due_date,
                "priority": priority,
                "tags": tags,
                **kwargs,
            }
        )
        return {"id": "created_1", "projectId": project_id or "inbox"}

    def update_task(self, task_id: str, project_id: str, **fields):
        self.updated_calls.append(
            {
                "task_id": task_id,
                "project_id": project_id,
                **fields,
            }
        )
        return {"id": task_id, "projectId": project_id, **fields}

    def complete_task(self, task_id: str, project_id: str) -> bool:
        self.completed_calls.append((task_id, project_id))
        return True


def test_sync_stores_project_id_in_local_mirror():
    """Synced tasks must store project ids locally so later write-backs are valid."""
    connector = DidaTaskConnector(client=_FakeDidaClient(), default_project_id="")
    connector.sync_tasks()

    with Session(get_engine()) as session:
        task = session.get(Task, "dida_task_1")
        assert task is not None
        assert task.project == "proj_1"
        session.delete(task)
        session.commit()


def test_sync_normalizes_utc_due_date_to_local_time(monkeypatch):
    """Dida UTC due dates should be converted back to local time in the mirror."""
    monkeypatch.setattr(settings, "timezone", "Asia/Shanghai")
    connector = DidaTaskConnector(
        client=_FakeDidaClient(sync_due_date="2026-04-28T10:00:00+0000"),
        default_project_id="",
    )
    connector.sync_tasks()

    with Session(get_engine()) as session:
        task = session.get(Task, "dida_task_1")
        assert task is not None
        assert task.due_at == "2026-04-28T18:00:00"
        session.delete(task)
        session.commit()


def test_sync_preserves_timed_block_metadata(monkeypatch):
    """Timed Dida tasks should keep start time, timezone, repeat rule, and immovable status locally."""
    monkeypatch.setattr(settings, "timezone", "Asia/Shanghai")
    connector = DidaTaskConnector(
        client=_FakeDidaClient(
            sync_start_date="2026-04-28T07:30:00+0000",
            sync_due_date="2026-04-28T09:30:00+0000",
            sync_repeat_flag="RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE,FR",
            sync_time_zone="Asia/Shanghai",
        ),
        default_project_id="",
    )
    connector.sync_tasks()

    with Session(get_engine()) as session:
        task = session.get(Task, "dida_task_1")
        assert task is not None
        assert task.start_at == "2026-04-28T15:30:00"
        assert task.due_at == "2026-04-28T17:30:00"
        assert task.time_zone == "Asia/Shanghai"
        assert task.repeat_flag == "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE,FR"
        assert task.movable is False
        session.delete(task)
        session.commit()


def test_mark_done_resolves_old_project_name_rows():
    """Older rows that stored project names should still resolve to real project ids."""
    fake_client = _FakeDidaClient()
    connector = DidaTaskConnector(client=fake_client, default_project_id="")

    with Session(get_engine()) as session:
        session.merge(
            Task(
                id="dida_legacy_row",
                source="dida365",
                external_id="legacy_task",
                title="legacy synced task",
                project="Study",
                status="todo",
                importance=3,
                urgency=3,
                energy_type="normal",
            )
        )
        session.commit()

    result = connector.mark_done("dida_legacy_row")
    assert result.success is True
    assert fake_client.completed_calls == [("legacy_task", "proj_1")]

    with Session(get_engine()) as session:
        task = session.get(Task, "dida_legacy_row")
        if task is not None:
            session.delete(task)
            session.commit()


def test_create_task_sends_local_offset_to_dida(monkeypatch):
    """Outbound Dida creates should include the configured local timezone offset."""
    monkeypatch.setattr(settings, "timezone", "Asia/Shanghai")
    fake_client = _FakeDidaClient()
    connector = DidaTaskConnector(client=fake_client, default_project_id="")

    result = connector.create_task_from_intent(
        title="timezone create",
        due_at="2026-04-28T18:00:00",
        priority="medium",
    )

    assert result.success is True
    assert fake_client.created_calls[0]["due_date"] == "2026-04-28T18:00:00+08:00"

    with Session(get_engine()) as session:
        task = session.get(Task, "dida_created_1")
        if task is not None:
            session.delete(task)
            session.commit()


def test_create_timed_block_sends_start_end_timezone_and_repeat(monkeypatch):
    """Timed recurring blocks should sync full scheduling metadata to Dida."""
    monkeypatch.setattr(settings, "timezone", "Asia/Shanghai")
    fake_client = _FakeDidaClient()
    connector = DidaTaskConnector(client=fake_client, default_project_id="")

    result = connector.create_task_from_intent(
        title="复习概率论",
        start_at="2026-04-28T15:30:00",
        due_at="2026-04-28T17:30:00",
        priority="medium",
        time_zone="Asia/Shanghai",
        repeat_flag="RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE,FR",
        reminders=["TRIGGER:PT0S"],
        tags=["event", "study"],
        movable=False,
    )

    assert result.success is True
    created = fake_client.created_calls[0]
    assert created["start_date"] == "2026-04-28T15:30:00+08:00"
    assert created["due_date"] == "2026-04-28T17:30:00+08:00"
    assert created["time_zone"] == "Asia/Shanghai"
    assert created["repeat_flag"] == "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE,FR"
    assert created["reminders"] == ["TRIGGER:PT0S"]
    assert created["tags"] == ["event", "study"]

    with Session(get_engine()) as session:
        task = session.get(Task, "dida_created_1")
        assert task is not None
        assert task.start_at == "2026-04-28T15:30:00"
        assert task.due_at == "2026-04-28T17:30:00"
        assert task.repeat_flag == "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE,FR"
        assert task.movable is False
        session.delete(task)
        session.commit()


def test_update_task_sends_local_offset_to_dida(monkeypatch):
    """Outbound Dida updates should include the configured local timezone offset."""
    monkeypatch.setattr(settings, "timezone", "Asia/Shanghai")
    fake_client = _FakeDidaClient()
    connector = DidaTaskConnector(client=fake_client, default_project_id="")

    with Session(get_engine()) as session:
        session.merge(
            Task(
                id="dida_update_tz",
                source="dida365",
                external_id="remote_update_tz",
                title="timezone update",
                project="proj_1",
                status="todo",
                importance=3,
                urgency=3,
                energy_type="normal",
            )
        )
        session.commit()

    result = connector.update_task(
        "dida_update_tz",
        TaskUpdate(due_at="2026-04-28T18:00:00"),
    )

    assert result.success is True
    assert fake_client.updated_calls[0]["dueDate"] == "2026-04-28T18:00:00+08:00"

    with Session(get_engine()) as session:
        task = session.get(Task, "dida_update_tz")
        if task is not None:
            session.delete(task)
            session.commit()
