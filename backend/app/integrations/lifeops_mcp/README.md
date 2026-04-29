# LifeOps MCP Integration

This directory will host the long-term MCP boundary between Hermes Agent and LifeOps.

## Purpose

Expose LifeOps as a clean tool surface so Hermes can:

- inspect task, calendar, goal, and review state
- create and update LifeOps records safely
- trigger planning and reflection workflows
- rely on LifeOps as the source of truth instead of duplicating state

## Design Rules

1. Hermes never writes directly to the LifeOps database.
2. Hermes only reads/writes through MCP tools.
3. Every write-capable tool should support post-write verification.
4. Tools should stay domain-shaped, not raw SQL-shaped.
5. Tool names should reflect user intent, not backend implementation details.

## First Tool Batch

### Tasks

- `lifeops_tasks_list`
- `lifeops_task_get`
- `lifeops_task_create`
- `lifeops_task_update`
- `lifeops_task_complete`
- `lifeops_task_cancel`

### Calendar

- `lifeops_calendar_list`
- `lifeops_calendar_create`

### Goals / Planning / Reviews

- `lifeops_goals_summary`
- `lifeops_plan_generate`
- `lifeops_plan_get`
- `lifeops_review_submit`
- `lifeops_review_recent`

### Memory / Reflection

- `lifeops_memory_long_term_get`
- `lifeops_reflections_recent`

## Recommended Implementation Order

1. Read-only tools
2. Write tools with verification
3. Planning/review workflow tools
4. Memory/reflection retrieval
5. Dida-oriented helper tools

## Example Read-Only Output Shape

```json
{
  "ok": true,
  "items": [
    {
      "id": "task_123",
      "title": "Review probability notes",
      "status": "todo",
      "start_at": "2026-05-01T15:30:00",
      "due_at": "2026-05-01T17:30:00"
    }
  ],
  "count": 1
}
```

## Example Write Output Shape

```json
{
  "ok": true,
  "action": "task_create",
  "created_id": "task_123",
  "verified": true,
  "record": {
    "id": "task_123",
    "title": "Review probability notes"
  }
}
```

## First Real Deliverable

The first real deliverable in this folder should be:

- a minimal MCP server entrypoint
- tool registration for read-only task/calendar tools
- adapters that call existing LifeOps service or API layers

## Long-Term Outcome

Once this boundary is stable, Hermes can become the outer agent runtime without replacing the personalized domain intelligence already built in LifeOps.
