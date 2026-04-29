# LifeOps Agent — Full Specification

> **A personal planning agent for study, deadlines, routines, and self-review.**
>
> 面向大学生学习、生活、DDL、科研项目和长期目标管理的个人规划 Agent。

核心原则：这个项目不要做成"聊天机器人"，而要做成"有数据、有状态、有工具、有确认机制、有复盘闭环的个人生活调度系统"。

---

## 1. Core Goal

1. 读取你的真实任务、日历、DDL、课程、项目
2. 根据你的作息、精力、历史拖延记录、任务估时误差，生成可执行计划
3. 主动识别过载、低估时间、任务冲突
4. 帮你拆任务、排时间块、推迟低价值任务
5. 你确认后写回任务系统
6. 晚上复盘
7. 每周生成执行力分析报告
8. 长期形成"懂你的个人执行系统"

---

## 2. Architecture (7 Layers)

1. **Data Intake Layer** — Read external data (tasks, calendar, manual input)
2. **Data Normalization Layer** — Unified internal schema
3. **Memory Layer** — SQLite storage for tasks, plans, reviews, preferences
4. **Planning Engine Layer** — Rule engine + LLM judgment + JSON output + human confirmation
5. **Agent Layer** — DailyPlannerAgent (v0), specialist agents later
6. **Execution Layer** — Proposed actions with confirmation mechanism
7. **Interaction Layer** — CLI / Web dashboard / notifications

---

## 3. Data Schemas

### Task Schema
```json
{
  "id": "task_001",
  "source": "manual",
  "title": "完成测度论 5.6 习题",
  "description": "",
  "project": "Measure Theory",
  "tags": ["math", "homework"],
  "status": "todo",
  "priority": 4,
  "importance": 5,
  "urgency": 4,
  "due_at": "2026-04-28T23:59:00",
  "estimated_minutes": 120,
  "actual_minutes": null,
  "energy_type": "deep_work",
  "difficulty": 4,
  "movable": true,
  "created_at": "2026-04-26T12:00:00"
}
```

### Calendar Event Schema
```json
{
  "id": "event_001",
  "source": "calendar",
  "title": "数学课",
  "start_at": "2026-04-26T08:00:00",
  "end_at": "2026-04-26T09:50:00",
  "location": "教学楼",
  "movable": false,
  "event_type": "class"
}
```

### Daily Plan Output Schema
```json
{
  "date": "2026-04-26",
  "pressure_level": "low | medium | high | extreme",
  "summary": "string",
  "main_risk": "string",
  "strategy": "string",
  "top_3": [],
  "time_blocks": [],
  "deferred_tasks": [],
  "risks": [],
  "proposed_actions": [],
  "review_questions": []
}
```

---

## 4. Planning Rules (Deterministic)

- `available_slots = day_range - fixed_events - meals - commute - sleep`
- `score = 2.0*importance + 2.0*urgency + 1.5*deadline_pressure + 1.0*difficulty + 1.0*historical_delay_penalty - 1.0*optionality`
- `deep_work <= 3 blocks/day`
- `total_planned_minutes <= available_minutes * 0.75`
- Deep work: 60–120 min; Light task: 15–45 min; Review: 10–30 min; Break: 10–20 min

---

## 5. Security & Permissions (v0.1)

| Operation | Permission |
|-----------|-----------|
| Read tasks | Allowed |
| Read calendar | Allowed |
| Generate plan | Allowed |
| Create task | Requires confirmation |
| Modify task | Requires confirmation |
| Delete task | Forbidden |
| Create calendar event | Requires confirmation |
| Delete calendar event | Forbidden |
| Send email | Forbidden |
| Auto-submit homework | Forbidden |
| Auto-payment | Permanently forbidden |

All external write operations support `dry_run = true`.

---

## 6. Version Roadmap

- **v0.0**: Mock demo — local JSON input, LLM plan generation, Markdown output
- **v0.1**: Local daily planner — FastAPI, SQLite, manual input, review loop
- **v0.2**: Dida/Calendar read-only integration
- **v0.3**: Confirmed writeback to external systems
- **v0.4**: Nightly review closed loop
- **v0.5**: Weekly review
- **v1.0**: Web dashboard + full daily workflow
- **v2.0**: Multi-agent architecture
- **v3.0**: Personal OS (Obsidian, email, GitHub, browser, local models)

---

## 7. Tech Stack (v0.1)

```
Python 3.11+
FastAPI
Pydantic
SQLite
SQLAlchemy / SQLModel
APScheduler (later)
Provider-agnostic LLM abstraction
```
