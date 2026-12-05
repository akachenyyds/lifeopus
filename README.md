# LifeOps Agent

**A personal planning agent for study, deadlines, routines, and self-review.**

> 面向大学生学习、生活、DDL、科研项目和长期目标管理的个人规划 Agent。
>
> 核心原则：不是聊天机器人，而是有数据、有状态、有工具、有确认机制、有复盘闭环的个人生活调度系统。

## Project overview

LifeOps Agent is a personal planning system that combines deterministic scheduling rules, persistent task and calendar state, and optional LLM-generated planning suggestions. It is intended for local development and personal use.

**Engineering highlights:** FastAPI endpoints, SQLite persistence, replaceable model providers, explicit plan approval, review-driven feedback, and a mock mode for experiments without API credentials.

**Development status:** prototype (v0.3.0). The code is publicly visible for review; the existing personal-use license remains unchanged. Do not expose the development server directly to the public internet or use real personal data when testing an external model provider.

## Quick Start (Real Data Flow)

```bash
# 1. Install
pip install -e ".[dev,llm]"

# 2. Configure
cp .env.example .env
# Default: LLM_PROVIDER=mock (no API key needed)

# 3. Seed sample data into SQLite database
python seed_data.py

# 4. Start server
python -m uvicorn backend.app.main:app --reload
# Open: http://localhost:8000
```

After startup, all data lives in `data/lifeops.db`. The default data flow is:

```
SQLite DB (tasks, events, preferences)
    ↓ DB connectors
Planning Engine → Plan saved to DB
    ↓
Review → Lessons → Next day context
```

### What happens at each step

| Step | What it does | Where data lives |
|------|-------------|-----------------|
| `seed_data.py` | Creates 6 sample tasks, 4 calendar events, default preferences & rules | SQLite DB |
| `POST /api/v1/plans/generate` | Reads tasks/events from DB, generates plan, saves result | SQLite DB |
| `POST /api/v1/reviews/daily` | Records review, computes lessons, feeds back to next plan | SQLite DB |

## Mock Mode vs Database Mode

| | Database (default) | Mock |
|---|---|---|
| **API** | `POST /plans/generate` with `use_mock: false` (default) | `POST /plans/generate` with `use_mock: true` |
| **CLI** | Available via `--source db` | `python run_daily_plan.py` |
| **Data source** | SQLite via `seed_data.py` or API creation | Hardcoded fixtures |
| **When to use** | Daily use, real planning | First demo, testing |

> **The API defaults to database mode.** Mock mode is opt-in for testing only.

## Web Dashboard

Access at `http://localhost:8000` after starting the server if the frontend build exists in `frontend/dist`. The API documentation is available at `/docs`.

| Page | Features |
|------|----------|
| **Today** | Generate daily plan, pressure gauge, top 3 tasks, time blocks |
| **Tasks** | Create/edit tasks, mark done, auto-split, filter by status |
| **Review** | Submit nightly review, get lessons and adjustment suggestions |
| **Weekly** | Aggregated 7-day report with insights |
| **Settings** | View/edit preferences and planning rules |

## API Endpoints

Base URL: `http://localhost:8000/api/v1`

| Method | Endpoint | Purpose |
|--------|----------|---------|
| `POST` | `/tasks` | Create a task |
| `GET` | `/tasks` | List tasks (filter: `?status=todo`) |
| `PATCH` | `/tasks/{id}` | Update task fields |
| `DELETE` | `/tasks/{id}` | Soft-delete (cancels, doesn't destroy) |
| `POST` | `/tasks/{id}/split` | Auto-split large tasks |
| `POST` | `/calendar-events` | Create calendar event |
| `GET` | `/calendar-events` | List events (filter: `?start=&end=`) |
| `POST` | `/plans/generate` | Generate daily plan |
| `GET` | `/plans` | List saved plans |
| `POST` | `/plans/{id}/approve` | Approve a plan |
| `POST` | `/reviews/daily` | Submit nightly review |
| `GET` | `/reviews` | List reviews |
| `GET` | `/reviews/weekly` | Weekly summary report |
| `GET` | `/settings/preferences` | Get all preferences |
| `PUT` | `/settings/preferences` | Update a preference |
| `GET` | `/settings/rules` | List planning rules |

## CLI

```bash
# Generate a mock plan for today
python run_daily_plan.py --source mock

# Generate for a specific date
python run_daily_plan.py --source mock --date 2026-04-28

# Generate from the real SQLite database
python run_daily_plan.py --source db --date 2026-04-28

# JSON output only
python run_daily_plan.py --source db --json-only
```

> The CLI defaults to mock fixtures; use `--source db` to read from SQLite.

## Architecture

```
SQLite DB ← seed_data.py / API writes
    ↓
DB Connectors (DbTaskConnector, DbCalendarConnector)
    ↓
Planning Engine (rules + scoring + capacity filtering)
    ↓
LLM Provider (Mock / Claude / OpenAI) → time block generation
    ↓
Proposed Actions → User Confirmation (via /approve)
    ↓
Nightly Review → Lessons → Next Day Context
```

## LLM Configuration

```bash
# .env — switch providers
LLM_PROVIDER=mock          # No API calls (default, fully functional)
LLM_PROVIDER=claude        # Requires ANTHROPIC_API_KEY
LLM_PROVIDER=openai        # Requires OPENAI_API_KEY
LLM_PROVIDER=grok          # Requires XAI_API_KEY and XAI_MODEL
```

### Experimental Grok integration

Install the optional LLM dependencies, set `LLM_PROVIDER=grok`, and supply `XAI_API_KEY` and an account-enabled chat model ID as `XAI_MODEL` in your local `.env`. The provider factory reuses the existing OpenAI-compatible adapter with the fixed endpoint `https://api.x.ai/v1` ([xAI API reference](https://api.x.ai/docs/)). Missing settings fall back to mock mode. Never commit your key or real planning data.

This is an experimental integration of the shared provider factory, not a claim that every chat or external integration path supports Grok. Live API compatibility, output quality and model-specific token settings require validation. Start with synthetic data and check API billing separately from any consumer subscription.

The system works fully in `mock` mode — the LLM provider only affects the quality of strategy text and time block reasoning, not the core planning logic.

## Testing

```bash
# Run the test suite (historical README reported 108 expected passes; rerun to verify)
python -m pytest -q

# Run constraint enforcement tests only
python -m pytest backend/tests/test_constraints.py -v

# Run API route tests
python -m pytest backend/tests/test_api.py -v
```

## Project Status

- [x] v0.1 — FastAPI + SQLite + mock planning engine
- [x] v0.2 — Real LLM providers + nightly review + weekly report + audit logging
- [x] v0.3 — TaskSplitter + web dashboard + constraint enforcement
- [ ] v0.4 — Dida365/TickTick read-only integration
- [ ] v0.5 — Confirmed writeback to external systems

## Tech Stack

- **Runtime:** Python 3.10+
- **API:** FastAPI + Pydantic
- **Database:** SQLite via SQLModel
- **LLM:** Provider-agnostic (Mock / Claude / OpenAI)
- **Frontend:** Vanilla HTML/CSS/JS (dark theme SPA)

## License

Private — Personal use only.
