"""Mock task connector for development and testing.

Provides realistic sample tasks for a university student scenario.
"""

import json
from datetime import datetime, timedelta

from backend.app.connectors.base_task_connector import BaseTaskConnector, ExternalActionResult
from backend.app.schemas.task_schema import TaskCreate, TaskUpdate


class MockTaskConnector(BaseTaskConnector):
    """Returns hardcoded mock tasks for testing the planning pipeline."""

    def __init__(self):
        self._tasks: list[dict] = []
        self._load_mock_data()

    def _load_mock_data(self) -> None:
        """Load realistic mock tasks for a university student."""
        today = datetime.now()
        self._tasks = [
            {
                "id": "task_001",
                "source": "mock",
                "title": "完成测度论 5.6 习题",
                "description": "Lebesgue 积分章节课后习题，第 1-8 题",
                "project": "Measure Theory",
                "tags": json.dumps(["math", "homework"]),
                "status": "todo",
                "importance": 5,
                "urgency": 4,
                "due_at": (today + timedelta(days=2)).replace(hour=23, minute=59).isoformat(),
                "estimated_minutes": 120,
                "energy_type": "deep_work",
                "difficulty": 4,
                "movable": True,
                "defer_count": 0,
            },
            {
                "id": "task_002",
                "source": "mock",
                "title": "整理 LifeOps Agent 项目 SPEC",
                "description": "把项目规划文档整理成可执行的 SPEC.md",
                "project": "LifeOps Agent",
                "tags": json.dumps(["coding", "project"]),
                "status": "todo",
                "importance": 4,
                "urgency": 3,
                "due_at": None,
                "estimated_minutes": 90,
                "energy_type": "deep_work",
                "difficulty": 3,
                "movable": True,
                "defer_count": 0,
            },
            {
                "id": "task_003",
                "source": "mock",
                "title": "研究新 AI 工具",
                "description": "了解最新的 AI coding 工具和 Agent 框架",
                "project": "Exploration",
                "tags": json.dumps(["ai", "research"]),
                "status": "todo",
                "importance": 2,
                "urgency": 1,
                "due_at": None,
                "estimated_minutes": 60,
                "energy_type": "light",
                "difficulty": 1,
                "movable": True,
                "defer_count": 2,
            },
            {
                "id": "task_004",
                "source": "mock",
                "title": "概率论作业 Chapter 7",
                "description": "多维随机变量习题",
                "project": "Probability Theory",
                "tags": json.dumps(["math", "homework"]),
                "status": "todo",
                "importance": 5,
                "urgency": 5,
                "due_at": (today + timedelta(days=1)).replace(hour=8, minute=0).isoformat(),
                "estimated_minutes": 90,
                "energy_type": "deep_work",
                "difficulty": 4,
                "movable": True,
                "defer_count": 1,
            },
            {
                "id": "task_005",
                "source": "mock",
                "title": "离散数学图论复习",
                "description": "复习图的基本概念、欧拉图、树",
                "project": "Discrete Math",
                "tags": json.dumps(["math", "review"]),
                "status": "todo",
                "importance": 4,
                "urgency": 2,
                "due_at": (today + timedelta(days=7)).isoformat(),
                "estimated_minutes": 60,
                "energy_type": "deep_work",
                "difficulty": 3,
                "movable": True,
                "defer_count": 0,
            },
            {
                "id": "task_006",
                "source": "mock",
                "title": "给李明轩备课（一次函数）",
                "description": "准备哈尔滨初二数学家教材料",
                "project": "Tutoring",
                "tags": json.dumps(["tutoring", "teaching"]),
                "status": "todo",
                "importance": 4,
                "urgency": 3,
                "due_at": (today + timedelta(days=3)).replace(hour=14, minute=0).isoformat(),
                "estimated_minutes": 45,
                "energy_type": "normal",
                "difficulty": 2,
                "movable": True,
                "defer_count": 0,
            },
        ]

    def sync_tasks(self) -> list[dict]:
        """Return mock tasks."""
        return self._tasks

    def create_task(self, task: TaskCreate) -> ExternalActionResult:
        """Simulate creating a task."""
        new_id = f"task_mock_{len(self._tasks) + 1:03d}"
        self._tasks.append({"id": new_id, **task.model_dump()})
        return ExternalActionResult(success=True, external_id=new_id)

    def update_task(self, task_id: str, updates: TaskUpdate) -> ExternalActionResult:
        """Simulate updating a task."""
        for t in self._tasks:
            if t["id"] == task_id:
                for k, v in updates.model_dump(exclude_none=True).items():
                    t[k] = v
                return ExternalActionResult(success=True, external_id=task_id)
        return ExternalActionResult(success=False, error=f"Task {task_id} not found")

    def mark_done(self, task_id: str) -> ExternalActionResult:
        """Simulate marking a task as done."""
        for t in self._tasks:
            if t["id"] == task_id:
                t["status"] = "done"
                return ExternalActionResult(success=True, external_id=task_id)
        return ExternalActionResult(success=False, error=f"Task {task_id} not found")
