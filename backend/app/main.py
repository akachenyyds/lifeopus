"""LifeOps Agent — FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.routes_calendar import router as calendar_router
from backend.app.api.routes_chat import router as chat_router
from backend.app.api.routes_goals import router as goals_router
from backend.app.api.routes_integrations import router as integrations_router
from backend.app.api.routes_plans import router as plans_router
from backend.app.api.routes_reviews import router as reviews_router
from backend.app.api.routes_settings import router as settings_router
from backend.app.api.routes_tasks import router as tasks_router
from backend.app.api.routes_weekly import router as weekly_router
from backend.app.config import settings
from backend.app.database import init_db
from backend.app.services.settings_service import SettingsService

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("lifeops")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database and seed defaults on startup."""
    init_db()
    svc = SettingsService()
    svc.seed_defaults()
    # Seed initial goals from user profile
    from backend.app.services.goal_service import get_goal_service
    get_goal_service().seed_initial_goals()
    logger.info(f"LifeOps Agent {settings.app_version} started (LLM: {settings.llm_provider})")

    telegram_started = False
    followup_started = False
    if settings.telegram_bot_token:
        try:
            from backend.app.services.telegram_service import start_telegram_bot
            from backend.app.services.telegram_followup_service import start_followup_worker
        except ModuleNotFoundError as exc:
            logger.warning("Telegram bot dependencies missing; skipping Telegram startup: %s", exc)
        else:
            start_telegram_bot(settings.telegram_bot_token)
            telegram_started = True
            if settings.telegram_followup_enabled:
                start_followup_worker()
                followup_started = True

    yield

    if followup_started:
        from backend.app.services.telegram_followup_service import stop_followup_worker

        stop_followup_worker()

    if telegram_started:
        try:
            from backend.app.services.telegram_service import stop_telegram_bot
        except ModuleNotFoundError:
            logger.warning("Telegram bot dependencies missing during shutdown; skipping Telegram cleanup")
        else:
            await stop_telegram_bot()
    logger.info("LifeOps Agent shutting down")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="A personal planning agent for study, deadlines, routines, and self-review.",
    lifespan=lifespan,
)

# CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Global error handler — structured error responses
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled error: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_error", "detail": str(exc)},
    )


# --- API routes (MUST be registered BEFORE static mount) ---
@app.get("/api/status")
async def status():
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "dry_run": settings.dry_run,
        "llm_provider": settings.llm_provider,
    }


@app.get("/api/health")
async def health():
    return {"status": "ok"}


app.include_router(tasks_router, prefix="/api/v1", tags=["Tasks"])
app.include_router(calendar_router, prefix="/api/v1", tags=["Calendar"])
app.include_router(plans_router, prefix="/api/v1", tags=["Plans"])
app.include_router(reviews_router, prefix="/api/v1", tags=["Reviews"])
app.include_router(weekly_router, prefix="/api/v1", tags=["Weekly & Audit"])
app.include_router(settings_router, prefix="/api/v1", tags=["Settings"])
app.include_router(integrations_router, tags=["Integrations"])
app.include_router(chat_router, tags=["Chat"])
app.include_router(goals_router, tags=["Goals"])

# Static files (web dashboard) — MUST be AFTER all API routes
# because mount("/") is a catch-all
static_dir = Path(__file__).parent.parent.parent / "frontend" / "dist"
if static_dir.exists():
    app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="frontend")
