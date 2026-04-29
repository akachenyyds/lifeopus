"""API route tests using FastAPI TestClient.

Tests all major endpoints for correct responses, validation, and edge cases.
The `client` fixture is provided by conftest.py.

Run with:
    python -m pytest backend/tests/test_api.py -v
"""


# ==================
#  Health & Status
# ==================

def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_status(client):
    r = client.get("/api/status")
    assert r.status_code == 200
    data = r.json()
    assert data["name"] == "LifeOps Agent"
    assert data["version"] == "0.3.0"
    assert "llm_provider" in data


# ==================
#  Tasks CRUD
# ==================

def test_create_task(client):
    r = client.post("/api/v1/tasks", json={
        "title": "Test Task",
        "importance": 4,
        "urgency": 3,
        "estimated_minutes": 60,
        "energy_type": "deep_work",
        "difficulty": 3,
    })
    assert r.status_code == 200
    data = r.json()
    assert data["title"] == "Test Task"
    assert data["status"] == "todo"
    assert data["importance"] == 4


def test_list_tasks(client):
    # Ensure at least one task exists
    client.post("/api/v1/tasks", json={"title": "List test", "importance": 1, "urgency": 1})
    r = client.get("/api/v1/tasks")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
    assert len(r.json()) >= 1


def test_list_tasks_filter(client):
    r = client.get("/api/v1/tasks?status=todo")
    assert r.status_code == 200
    for t in r.json():
        assert t["status"] == "todo"


def test_list_tasks_defaults_to_active_only(client):
    active = client.post("/api/v1/tasks", json={"title": "Active Default", "importance": 3, "urgency": 3}).json()
    done = client.post("/api/v1/tasks", json={"title": "Done Default", "importance": 3, "urgency": 3}).json()
    client.patch(f"/api/v1/tasks/{done['id']}", json={"status": "done"})

    default_list = client.get("/api/v1/tasks")
    assert default_list.status_code == 200
    titles = [task["title"] for task in default_list.json()]
    assert active["title"] in titles
    assert done["title"] not in titles

    full_list = client.get("/api/v1/tasks?active_only=false")
    assert full_list.status_code == 200
    full_titles = [task["title"] for task in full_list.json()]
    assert done["title"] in full_titles


def test_get_task_by_id(client):
    r = client.post("/api/v1/tasks", json={"title": "Lookup", "importance": 3, "urgency": 3})
    task_id = r.json()["id"]
    r = client.get(f"/api/v1/tasks/{task_id}")
    assert r.status_code == 200
    assert r.json()["title"] == "Lookup"


def test_get_task_not_found(client):
    r = client.get("/api/v1/tasks/nonexistent_id_xyz")
    assert r.status_code == 404


def test_update_task(client):
    r = client.post("/api/v1/tasks", json={"title": "Update Me", "importance": 2, "urgency": 2})
    task_id = r.json()["id"]
    r = client.patch(f"/api/v1/tasks/{task_id}", json={"status": "done"})
    assert r.status_code == 200
    assert r.json()["status"] == "done"


def test_soft_delete(client):
    """DELETE = cancel, not destroy (SPEC §5)."""
    r = client.post("/api/v1/tasks", json={"title": "Del Me", "importance": 1, "urgency": 1})
    task_id = r.json()["id"]
    r = client.delete(f"/api/v1/tasks/{task_id}")
    assert r.status_code == 200
    assert r.json()["cancelled"] is True
    # Task still exists
    r = client.get(f"/api/v1/tasks/{task_id}")
    assert r.json()["status"] == "cancelled"


def test_create_task_missing_title(client):
    r = client.post("/api/v1/tasks", json={"importance": 3, "urgency": 3})
    assert r.status_code == 422


# ==================
#  Task Splitting
# ==================

def test_split_small_task(client):
    r = client.post("/api/v1/tasks", json={
        "title": "Quick email", "importance": 2, "urgency": 2,
        "estimated_minutes": 30, "difficulty": 1,
    })
    r = client.post(f"/api/v1/tasks/{r.json()['id']}/split")
    assert r.status_code == 200
    assert r.json()["needs_split"] is False


def test_split_large_task(client):
    r = client.post("/api/v1/tasks", json={
        "title": "Write research paper", "importance": 5, "urgency": 4,
        "estimated_minutes": 300, "difficulty": 5, "energy_type": "deep_work",
    })
    r = client.post(f"/api/v1/tasks/{r.json()['id']}/split")
    assert r.status_code == 200
    assert r.json()["needs_split"] is True
    assert len(r.json()["subtasks"]) > 1


# ==================
#  Calendar Events
# ==================

def test_create_calendar_event(client):
    r = client.post("/api/v1/calendar-events", json={
        "title": "Math Class",
        "start_at": "2026-04-27T08:00:00",
        "end_at": "2026-04-27T09:50:00",
        "event_type": "class",
    })
    assert r.status_code == 200
    assert r.json()["title"] == "Math Class"


def test_list_calendar_events(client):
    r = client.get("/api/v1/calendar-events?start=2026-04-27&end=2026-04-27")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_delete_calendar_event_forbidden(client):
    r = client.post("/api/v1/calendar-events", json={
        "title": "Protected Event",
        "start_at": "2026-04-27T10:00:00",
        "end_at": "2026-04-27T11:00:00",
        "event_type": "other",
    })
    event_id = r.json()["id"]

    r = client.delete(f"/api/v1/calendar-events/{event_id}")
    assert r.status_code == 403
    assert "forbidden" in r.json()["detail"].lower()


# ==================
#  Plan Generation
# ==================

def test_generate_plan_mock(client):
    r = client.post("/api/v1/plans/generate", json={"date": "2026-04-27", "use_mock": True})
    assert r.status_code == 200
    data = r.json()
    plan = data["plan"]
    assert "pressure_level" in plan
    assert "top_3" in plan
    assert "time_blocks" in plan
    assert data["source"] == "mock"


def test_generate_plan_db(client):
    r = client.post("/api/v1/plans/generate", json={"date": "2026-04-27", "use_mock": False})
    assert r.status_code == 200
    assert "plan_id" in r.json()
    assert r.json()["source"] == "database"


def test_capacity_ratio_preference_affects_api_plan(client):
    client.put(
        "/api/v1/settings/preferences",
        json={"key": "planning_capacity_ratio", "value": "1.0"},
    )
    full = client.post(
        "/api/v1/plans/generate",
        json={"date": "2026-05-01", "use_mock": True},
    ).json()["plan"]

    client.put(
        "/api/v1/settings/preferences",
        json={"key": "planning_capacity_ratio", "value": "0.1"},
    )
    tiny = client.post(
        "/api/v1/plans/generate",
        json={"date": "2026-05-01", "use_mock": True},
    ).json()["plan"]

    client.put(
        "/api/v1/settings/preferences",
        json={"key": "planning_capacity_ratio", "value": "0.75"},
    )

    full_blocks = [b for b in full["time_blocks"] if b.get("block_type") != "fixed_event"]
    tiny_blocks = [b for b in tiny["time_blocks"] if b.get("block_type") != "fixed_event"]

    assert len(tiny_blocks) < len(full_blocks)


def test_list_plans(client):
    r = client.get("/api/v1/plans")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
    assert len(r.json()) >= 1


def test_approve_plan(client):
    r = client.post("/api/v1/plans/generate", json={"date": "2026-04-28", "use_mock": True})
    plan_id = r.json()["plan_id"]
    r = client.post(f"/api/v1/plans/{plan_id}/approve")
    assert r.status_code == 200
    assert r.json()["approved"] is True


# ==================
#  Reviews
# ==================

def test_submit_review(client):
    r = client.post("/api/v1/tasks", json={
        "title": "Review Test", "importance": 3, "urgency": 3, "estimated_minutes": 60,
    })
    task_id = r.json()["id"]
    r = client.post("/api/v1/reviews/daily", json={
        "date": "2026-04-27",
        "energy_level": 3,
        "task_completions": [{"task_id": task_id, "completed": True, "actual_minutes": 45}],
    })
    assert r.status_code == 200
    assert r.json()["completion_rate"] == 1.0


def test_submit_review_accepts_legacy_external_interrupt_alias(client):
    r = client.post("/api/v1/tasks", json={
        "title": "Legacy Review Alias", "importance": 3, "urgency": 3,
    })
    task_id = r.json()["id"]

    r = client.post("/api/v1/reviews/daily", json={
        "date": "2026-04-27",
        "energy_level": 3,
        "task_completions": [{
            "task_id": task_id,
            "completed": False,
            "failure_reason": "external_interrupt",
        }],
    })
    assert r.status_code == 200
    assert r.json()["main_failure_reason"] == "unexpected_event"


def test_list_reviews(client):
    r = client.get("/api/v1/reviews")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ==================
#  Weekly Review
# ==================

def test_weekly_review(client):
    r = client.get("/api/v1/reviews/weekly?week_end=2026-04-27")
    assert r.status_code == 200
    report = r.json()["report"]
    assert "avg_completion_rate" in report
    assert "insights" in report


# ==================
#  Settings
# ==================

def test_get_preferences(client):
    r = client.get("/api/v1/settings/preferences")
    assert r.status_code == 200


def test_get_rules(client):
    r = client.get("/api/v1/settings/rules")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ==================
#  Audit Logs
# ==================

def test_audit_logs(client):
    r = client.get("/api/v1/audit-logs")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
