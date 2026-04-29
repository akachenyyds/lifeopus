"""LifeOps Agent — Database setup and session management."""

from pathlib import Path

from sqlalchemy import inspect
from sqlmodel import Session, SQLModel, create_engine

from backend.app.config import settings

# Ensure data directory exists
Path(settings.database_url.replace("sqlite:///", "")).parent.mkdir(parents=True, exist_ok=True)

# Module-level engine reference — can be swapped for testing
_engine = create_engine(
    settings.database_url,
    echo=False,
    connect_args={"check_same_thread": False},  # SQLite specific
)


def get_engine():
    """Get the current database engine. Use this instead of _engine directly."""
    return _engine


def set_engine(engine) -> None:
    """Override the database engine (used for testing with in-memory SQLite)."""
    global _engine
    _engine = engine


def init_db() -> None:
    """Create all tables and patch legacy SQLite schemas forward when needed."""
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    _repair_legacy_schema(engine)


def get_session() -> Session:
    """Get a database session using the current engine."""
    return Session(get_engine())


def _repair_legacy_schema(engine) -> None:
    """Backfill columns that `create_all()` cannot add to an existing SQLite table."""
    if not str(engine.url).startswith("sqlite"):
        return

    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    if "tasks" not in table_names:
        return

    task_columns = {column["name"] for column in inspector.get_columns("tasks")}
    missing_columns: list[tuple[str, str]] = []
    if "start_at" not in task_columns:
        missing_columns.append(("start_at", "VARCHAR"))
    if "time_zone" not in task_columns:
        missing_columns.append(("time_zone", "VARCHAR"))
    if "repeat_flag" not in task_columns:
        missing_columns.append(("repeat_flag", "VARCHAR"))

    if not missing_columns:
        return

    with engine.begin() as connection:
        for column_name, column_type in missing_columns:
            connection.exec_driver_sql(
                f"ALTER TABLE tasks ADD COLUMN {column_name} {column_type}"
            )
