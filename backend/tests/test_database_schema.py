"""Regression tests for legacy database schema repair."""

from sqlmodel import create_engine

from backend.app.database import get_engine, init_db, set_engine


def test_init_db_backfills_missing_task_timing_columns(tmp_path):
    """Older SQLite task tables should gain newly introduced timing columns at startup."""
    db_path = tmp_path / "legacy_lifeops.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    original_engine = get_engine()

    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                """
                CREATE TABLE tasks (
                    id VARCHAR PRIMARY KEY,
                    source VARCHAR NOT NULL,
                    external_id VARCHAR,
                    title VARCHAR NOT NULL,
                    description VARCHAR,
                    project VARCHAR,
                    tags VARCHAR,
                    status VARCHAR NOT NULL,
                    priority INTEGER,
                    importance INTEGER NOT NULL,
                    urgency INTEGER NOT NULL,
                    due_at VARCHAR,
                    estimated_minutes INTEGER,
                    actual_minutes INTEGER,
                    energy_type VARCHAR NOT NULL,
                    difficulty INTEGER NOT NULL,
                    movable BOOLEAN NOT NULL,
                    defer_count INTEGER NOT NULL,
                    created_at VARCHAR NOT NULL,
                    updated_at VARCHAR NOT NULL
                )
                """
            )

        set_engine(engine)
        init_db()

        with engine.connect() as connection:
            columns = {
                row[1]
                for row in connection.exec_driver_sql("PRAGMA table_info(tasks)").fetchall()
            }

        assert "start_at" in columns
        assert "time_zone" in columns
        assert "repeat_flag" in columns
    finally:
        set_engine(original_engine)
