"""LifeOps Agent — Application configuration."""

from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # App
    app_name: str = "LifeOps Agent"
    app_version: str = "0.3.0"
    log_level: str = "INFO"
    timezone: str = "Asia/Shanghai"
    dry_run: bool = True

    # Database
    database_url: str = "sqlite:///./data/lifeops.db"

    # LLM Provider: mock | openai | claude | deepseek | gemini | grok
    llm_provider: str = "mock"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-20250514"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    xai_api_key: str = ""
    xai_model: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-pro"

    # Planning defaults
    max_deep_work_blocks: int = 3
    buffer_minutes: int = 15
    planning_capacity_ratio: float = 0.75
    default_wake_time: str = "07:00"
    default_sleep_time: str = "00:00"

    # Telegram Bot
    telegram_bot_token: str = ""
    telegram_followup_enabled: bool = True
    telegram_followup_delay_minutes: int = 5
    telegram_followup_poll_seconds: int = 60

    # Intent parsing
    intent_confidence_threshold: float = 0.7

    # Dida365 / TickTick
    dida_client_id: str = ""
    dida_client_secret: str = ""
    dida_access_token: str = ""
    dida_default_project_id: str = ""

    # Paths
    data_dir: Path = Path("data")
    markdown_logs_dir: Path = Path("data/markdown_logs")
    exports_dir: Path = Path("data/exports")

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
