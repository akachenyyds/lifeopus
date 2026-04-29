"""Pytest configuration and fixtures for LifeOps Agent tests.

This conftest.py sets up an in-memory SQLite database and provides
a FastAPI TestClient fixture that works with both `pytest` and `python -m pytest`.
"""

import os
import sys
from pathlib import Path

import pytest

# Force mock LLM during tests — never call real APIs
os.environ["LLM_PROVIDER"] = "mock"

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlmodel import SQLModel, create_engine

# --- Setup test database BEFORE importing app ---
_test_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})

from backend.app.database import set_engine
set_engine(_test_engine)

# Import models to register SQLModel metadata
from backend.app.models.task import Task  # noqa: F401
from backend.app.models.auto_reflection import AutoReflection  # noqa: F401
from backend.app.models.calendar_event import CalendarEvent  # noqa: F401
from backend.app.models.daily_plan import DailyPlan, PlanBlock  # noqa: F401
from backend.app.models.daily_state_signal import DailyStateSignal  # noqa: F401
from backend.app.models.review import DailyReview  # noqa: F401
from backend.app.models.preference import UserPreference, PlanningRule, AuditLog  # noqa: F401
from backend.app.models.inbox_event import InboxEvent  # noqa: F401
from backend.app.models.goal import Goal  # noqa: F401

# Create all tables
SQLModel.metadata.create_all(_test_engine)

# Seed defaults
from backend.app.services.settings_service import SettingsService
SettingsService().seed_defaults()


@pytest.fixture(scope="session")
def client():
    """Provide a FastAPI TestClient with lifespan events.

    Uses session scope so the DB state accumulates across tests
    (matching the original test design where later tests depend on
    data created by earlier tests).
    """
    from backend.app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        yield c
