"""Seed the database with mock data for testing.

Usage:
    python seed_data.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from backend.app.database import init_db
from backend.app.schemas.calendar_schema import CalendarEventCreate
from backend.app.schemas.task_schema import EnergyType, TaskCreate
from backend.app.services.calendar_service import CalendarService
from backend.app.services.settings_service import SettingsService
from backend.app.services.task_service import TaskService


def seed():
    print("Initializing database...")
    init_db()

    task_svc = TaskService()
    cal_svc = CalendarService()
    settings_svc = SettingsService()

    # Check if already seeded
    existing = task_svc.list_all()
    if existing:
        print(f"Database already has {len(existing)} tasks. Skipping seed.")
        return

    print("Seeding tasks...")
    tasks = [
        TaskCreate(
            title="完成测度论 5.6 习题",
            description="Lebesgue 积分章节课后习题，第 1-8 题",
            project="Measure Theory",
            tags=["math", "homework"],
            importance=5, urgency=4,
            due_at="2026-04-28T23:59:00",
            estimated_minutes=120,
            energy_type=EnergyType.DEEP_WORK,
            difficulty=4,
        ),
        TaskCreate(
            title="整理 LifeOps Agent 项目 SPEC",
            description="把项目规划文档整理成可执行的 SPEC.md",
            project="LifeOps Agent",
            tags=["coding", "project"],
            importance=4, urgency=3,
            estimated_minutes=90,
            energy_type=EnergyType.DEEP_WORK,
            difficulty=3,
        ),
        TaskCreate(
            title="研究新 AI 工具",
            description="了解最新的 AI coding 工具和 Agent 框架",
            project="Exploration",
            tags=["ai", "research"],
            importance=2, urgency=1,
            estimated_minutes=60,
            energy_type=EnergyType.LIGHT,
            difficulty=1,
        ),
        TaskCreate(
            title="概率论作业 Chapter 7",
            description="多维随机变量习题",
            project="Probability Theory",
            tags=["math", "homework"],
            importance=5, urgency=5,
            due_at="2026-04-27T08:00:00",
            estimated_minutes=90,
            energy_type=EnergyType.DEEP_WORK,
            difficulty=4,
        ),
        TaskCreate(
            title="离散数学图论复习",
            description="复习图的基本概念、欧拉图、树",
            project="Discrete Math",
            tags=["math", "review"],
            importance=4, urgency=2,
            due_at="2026-05-03T23:59:00",
            estimated_minutes=60,
            energy_type=EnergyType.DEEP_WORK,
            difficulty=3,
        ),
        TaskCreate(
            title="给李明轩备课（一次函数）",
            description="准备哈尔滨初二数学家教材料",
            project="Tutoring",
            tags=["tutoring", "teaching"],
            importance=4, urgency=3,
            due_at="2026-04-29T14:00:00",
            estimated_minutes=45,
            energy_type=EnergyType.NORMAL,
            difficulty=2,
        ),
    ]

    for t in tasks:
        created = task_svc.create(t)
        print(f"  + {created.title} [{created.id}]")

    print("\nSeeding calendar events...")
    events = [
        CalendarEventCreate(
            title="概率论课",
            start_at="2026-04-26T08:00:00",
            end_at="2026-04-26T09:50:00",
            location="教学楼 A301",
            event_type="class",
        ),
        CalendarEventCreate(
            title="午餐",
            start_at="2026-04-26T11:30:00",
            end_at="2026-04-26T12:30:00",
            location="食堂",
            event_type="meal",
        ),
        CalendarEventCreate(
            title="离散数学课",
            start_at="2026-04-26T14:00:00",
            end_at="2026-04-26T15:50:00",
            location="教学楼 B201",
            event_type="class",
        ),
        CalendarEventCreate(
            title="晚餐",
            start_at="2026-04-26T17:30:00",
            end_at="2026-04-26T18:30:00",
            location="食堂",
            event_type="meal",
        ),
    ]

    for e in events:
        created = cal_svc.create(e)
        print(f"  + {created.title} [{created.id}]")

    print("\nSeeding settings...")
    settings_svc.seed_defaults()
    print("  + Default preferences and rules seeded")

    print("\nDone! Database seeded successfully.")


if __name__ == "__main__":
    seed()
