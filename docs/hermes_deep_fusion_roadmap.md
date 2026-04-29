# Hermes x LifeOps Deep Fusion Roadmap

## Goal

Build a long-running Hermes-based agent experience without losing the parts that make LifeOps valuable:

- LifeOps remains the source of truth for tasks, calendar events, plans, reviews, goals, and Dida sync state.
- Hermes becomes the outer agent runtime for memory, long-running execution, scheduling, multi-surface messaging, skills, and delegated work.
- The final user experience feels like one assistant, not two stitched tools.

## Core Principle

Do not rebuild LifeOps inside Hermes.

Instead:

- `LifeOps` owns structured personal data and domain rules.
- `Hermes` owns agent runtime, orchestration, scheduling, memory layering, and autonomous execution.
- Integration happens through a dedicated `lifeops_mcp` boundary.

## Target Architecture

```text
User
  |
  v
Hermes Gateway / CLI / Telegram
  |
  v
Hermes Agent Loop
  |- Memory (USER.md / MEMORY.md / optional provider)
  |- Skills
  |- Cron
  |- Subagents
  |- MCP Clients
         |
         v
   lifeops_mcp_server
         |
         v
   LifeOps FastAPI + DB + Dida connector
```

## Ownership Model

### LifeOps owns

- Tasks
- Calendar events
- Goals
- Daily plans
- Daily reviews
- Long-term personal operating rules
- Dida sync truth
- Post-task reflection records

### Hermes owns

- Long-running agent sessions
- Cross-platform messaging
- Cron scheduling
- Skill execution
- Delegation / parallel agent workflows
- Persistent runtime memory for non-domain operational knowledge

### Shared, but with a primary owner

- User identity and communication style
  - Primary owner: LifeOps
  - Mirrored into Hermes `USER.md`

- Project / environment facts
  - Primary owner: Hermes `MEMORY.md`
  - Pulled from LifeOps only when relevant

## What "Deep Fusion" Means Here

Deep fusion is not just "Hermes can call one API."

It means:

1. Hermes can read and write LifeOps through stable tools.
2. Hermes uses LifeOps data as first-class planning context.
3. Hermes cron can trigger LifeOps workflows.
4. LifeOps reflections and planning outputs influence future Hermes decisions.
5. The user sees one coherent assistant voice and one coherent execution model.

## Delivery Phases

## Phase 0 - Integration Contract

Target: 3-5 days

Deliverables:

- Finalize system ownership boundaries
- Choose a single external messaging entrypoint for the long term
- Define the first MCP tool surface
- Define execution verification rules

Exit criteria:

- We can answer "who owns this data?" for every major object.
- We can answer "what must Hermes verify before it says success?"

## Phase 1 - LifeOps MCP Server (Read/Write Core)

Target: 1-2 weeks

Deliverables:

- `lifeops_mcp` package scaffold
- MCP tools for tasks
- MCP tools for calendar events
- MCP tools for goals summary
- MCP tools for plan generation
- MCP tools for review submission

First tool batch:

- `lifeops_tasks_list`
- `lifeops_task_create`
- `lifeops_task_update`
- `lifeops_task_complete`
- `lifeops_task_cancel`
- `lifeops_calendar_list`
- `lifeops_calendar_create`
- `lifeops_goals_summary`
- `lifeops_plan_generate`
- `lifeops_review_submit`

Exit criteria:

- Hermes can create, update, and inspect LifeOps state without touching the DB directly.

## Phase 2 - Memory Bridge

Target: 1-2 weeks

Deliverables:

- LifeOps long-term memory exporter for Hermes `USER.md`
- Dynamic reflection retrieval tools
- Review/plan insight retrieval tools
- A sync strategy between LifeOps memory and Hermes memory

Memory split:

- Stable personal identity, priorities, and rules -> LifeOps -> Hermes `USER.md`
- Runtime environment facts and operational learnings -> Hermes `MEMORY.md`
- Rich structured episodic memory -> queried from LifeOps via tool calls

Exit criteria:

- Hermes starts sessions with a correct stable user model.
- Hermes can retrieve recent behavior patterns instead of only relying on static prompt text.

## Phase 3 - Skill Layer

Target: 2 weeks

Deliverables:

- Hermes skills dedicated to LifeOps flows
- Reusable workflows for planning, syncing, and reflection

First skill batch:

- `lifeops_plan_day`
- `lifeops_sync_schedule_to_dida`
- `lifeops_end_of_block_reflection`
- `lifeops_weekly_reset`
- `lifeops_goal_alignment_check`

Exit criteria:

- Hermes stops using raw tool chains for every task and starts using repeatable LifeOps-native workflows.

## Phase 4 - Unified Messaging and Scheduling

Target: 1-2 weeks

Deliverables:

- Hermes gateway becomes the primary Telegram-facing surface
- LifeOps follow-up prompts become Hermes-triggered workflows
- Hermes cron triggers LifeOps plan/review/reflection tasks

Migration rule:

- Do not keep two autonomous bots talking to the user long-term.
- One visible assistant surface is the goal.

Exit criteria:

- Daily briefings, post-task reflections, and periodic checks are all driven by Hermes using LifeOps tools.

## Phase 5 - Execution Verification Layer

Target: 1 week

Deliverables:

- Standard success/failure payloads
- Post-write verification reads
- Unified reply templates

Required rule:

- Hermes must not claim a task/event/sync succeeded until the result is confirmed from LifeOps and, when relevant, Dida.

Exit criteria:

- No more "said it did it, but it didn't."

## Phase 6 - Evaluation and Reliability

Target: ongoing, first pass 2 weeks

Deliverables:

- Real conversation eval set
- Tool-chain regression scenarios
- Scheduling regression scenarios
- Reflection-to-planning regression scenarios

Track these use cases:

- "Plan my afternoon from my classes and current tasks"
- "Sync this schedule to Dida"
- "Ask me how that block felt after it ends"
- "Rewrite this markdown based on my operating style"
- "Tell me what to cut when today is overloaded"

Exit criteria:

- Upgrades are measured against real expectations, not just intuition.

## 12-Week Suggested Timeline

### Weeks 1-2

- Phase 0
- Start Phase 1
- Freeze ownership model
- Implement first read-only MCP tools

### Weeks 3-4

- Finish core read/write MCP tools
- Add verification contracts
- Start memory bridge

### Weeks 5-6

- Finish memory bridge
- Create first LifeOps Hermes skills
- Start internal dogfooding with Hermes calling LifeOps

### Weeks 7-8

- Move scheduled follow-ups and briefings into Hermes cron
- Reduce duplicate logic between Hermes and LifeOps

### Weeks 9-10

- Unify Telegram-facing surface
- Add richer delegated workflows and multi-step plans

### Weeks 11-12

- Build eval harness
- Tune reliability
- Decide what old LifeOps chat/orchestration logic can be retired

## Anti-Patterns To Avoid

- Two sources of truth for tasks or memory
- Hermes directly mutating SQLite
- Two Telegram bots both acting autonomously
- Prompt-only integration with no verification
- Migrating everything at once before the MCP boundary is solid

## Immediate First Milestone

The first milestone is not "install Hermes."

The first milestone is:

1. Create the `lifeops_mcp` package
2. Define the first tool contracts
3. Implement read-only tools first
4. Add one Hermes config entry pointing at the MCP server
5. Prove Hermes can inspect real LifeOps state safely

## Definition of Success

This integration is successful when:

- Hermes feels as capable as a general agent
- LifeOps still feels deeply personalized
- The user experiences one assistant with real memory, real execution, and real follow-through
- Personal planning quality improves, instead of getting diluted by a generic agent layer
