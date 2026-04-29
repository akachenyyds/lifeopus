"""API validation regression tests."""


def test_create_task_rejects_invalid_importance(client):
    response = client.post(
        "/api/v1/tasks",
        json={
            "title": "Impossible priority",
            "importance": 99,
            "urgency": 3,
        },
    )
    assert response.status_code == 422


def test_update_task_rejects_invalid_importance(client):
    created = client.post(
        "/api/v1/tasks",
        json={
            "title": "Editable task",
            "importance": 3,
            "urgency": 3,
        },
    )
    task_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"importance": 99},
    )
    assert response.status_code == 422


def test_create_calendar_event_rejects_end_before_start(client):
    response = client.post(
        "/api/v1/calendar-events",
        json={
            "title": "Broken event",
            "start_at": "2026-04-27T10:00:00",
            "end_at": "2026-04-27T09:00:00",
            "event_type": "other",
        },
    )
    assert response.status_code == 422
