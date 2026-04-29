"""User acceptance test — the real database flow, end-to-end.

This test simulates what a real user does:
1. Create tasks via API
2. Create calendar events via API
3. Generate a plan (DB mode, NOT mock)
4. Verify the plan references the user's actual tasks
5. Change a planning preference
6. Regenerate the plan and verify the constraint took effect

If this test passes, the "daily use" path works.

Run with:
    python -m pytest backend/tests/test_acceptance.py -v
"""

import pytest


@pytest.fixture(scope="module")
def state():
    """Shared state across acceptance test steps."""
    return {}


# ── Step 1: Create tasks ──

def test_step1_create_tasks(client, state):
    """User creates real tasks via the API."""
    tasks_to_create = [
        {
            "title": "完成线性代数作业",
            "importance": 5,
            "urgency": 5,
            "estimated_minutes": 90,
            "energy_type": "deep_work",
            "difficulty": 4,
            "due_at": "2026-05-02T23:59:00",
        },
        {
            "title": "整理本周笔记",
            "importance": 3,
            "urgency": 2,
            "estimated_minutes": 45,
            "energy_type": "light",
            "difficulty": 1,
        },
        {
            "title": "准备组会报告",
            "importance": 4,
            "urgency": 4,
            "estimated_minutes": 120,
            "energy_type": "deep_work",
            "difficulty": 3,
            "due_at": "2026-05-01T14:00:00",
        },
    ]

    created_ids = []
    for task_data in tasks_to_create:
        r = client.post("/api/v1/tasks", json=task_data)
        assert r.status_code == 200, f"Failed to create task: {r.text}"
        data = r.json()
        assert data["title"] == task_data["title"]
        assert data["status"] == "todo"
        created_ids.append(data["id"])

    state["task_ids"] = created_ids
    state["task_titles"] = [t["title"] for t in tasks_to_create]


# ── Step 2: Create calendar events ──

def test_step2_create_events(client, state):
    """User creates real calendar events via the API."""
    events_to_create = [
        {
            "title": "概率论课",
            "start_at": "2026-05-01T08:00:00",
            "end_at": "2026-05-01T09:50:00",
            "event_type": "class",
        },
        {
            "title": "午餐",
            "start_at": "2026-05-01T12:00:00",
            "end_at": "2026-05-01T13:00:00",
            "event_type": "meal",
        },
    ]

    for event_data in events_to_create:
        r = client.post("/api/v1/calendar-events", json=event_data)
        assert r.status_code == 200, f"Failed to create event: {r.text}"
        assert r.json()["title"] == event_data["title"]


# ── Step 3: Generate plan from DB ──

def test_step3_generate_plan_from_db(client, state):
    """User generates a plan from their real DB data (NOT mock)."""
    r = client.post("/api/v1/plans/generate", json={
        "date": "2026-05-01",
        "use_mock": False,  # THIS IS THE KEY: use real DB data
    })
    assert r.status_code == 200, f"Plan generation failed: {r.text}"

    data = r.json()
    assert data["source"] == "database", "Should use database, not mock"
    assert "plan_id" in data

    plan = data["plan"]
    assert plan["date"] == "2026-05-01"
    assert plan["pressure_level"] in ("low", "medium", "high", "extreme")

    # The plan should reference actual user tasks, not mock fixtures
    all_titles_in_plan = set()
    for t in plan.get("top_3", []):
        all_titles_in_plan.add(t["title"])
    for b in plan.get("time_blocks", []):
        if b.get("title"):
            all_titles_in_plan.add(b["title"])

    # At least one of our created tasks should appear in the plan
    user_tasks_in_plan = all_titles_in_plan & set(state["task_titles"])
    assert len(user_tasks_in_plan) > 0, (
        f"Plan should contain user's tasks. "
        f"Plan has: {all_titles_in_plan}, expected some of: {state['task_titles']}"
    )

    state["first_plan_id"] = data["plan_id"]
    state["first_plan"] = plan


# ── Step 4: Change a preference ──

def test_step4_modify_preference(client, state):
    """User changes max_deep_work_blocks to 0 via settings API."""
    r = client.put("/api/v1/settings/preferences", json={
        "key": "max_deep_work_blocks",
        "value": "0",
    })
    assert r.status_code == 200

    # Verify the change persisted
    r = client.get("/api/v1/settings/preferences")
    assert r.status_code == 200
    prefs = r.json()
    assert prefs.get("max_deep_work_blocks") == "0", (
        f"Preference not updated. Got: {prefs}"
    )


# ── Step 5: Regenerate and verify constraint ──

def test_step5_regenerate_with_new_constraint(client, state):
    """After setting max_deep_work_blocks=0, plan should have zero deep work blocks."""
    r = client.post("/api/v1/plans/generate", json={
        "date": "2026-05-01",
        "use_mock": False,
    })
    assert r.status_code == 200

    plan = r.json()["plan"]
    time_blocks = plan.get("time_blocks", [])

    deep_blocks = [b for b in time_blocks if b.get("block_type") == "deep_work"]
    assert len(deep_blocks) == 0, (
        f"After setting max_deep_work_blocks=0, expected 0 deep_work blocks. "
        f"Got {len(deep_blocks)}: {[b['title'] for b in deep_blocks]}"
    )

    # Also verify no false energy_drain risk
    risks = plan.get("risks", [])
    energy_risks = [r for r in risks if r.get("risk_type") == "energy_drain"]
    assert len(energy_risks) == 0, (
        f"With 0 deep work blocks, should have no energy_drain risk. Got: {energy_risks}"
    )

    state["second_plan"] = plan

    # Clean up: restore default
    client.put("/api/v1/settings/preferences", json={
        "key": "max_deep_work_blocks",
        "value": "3",
    })
