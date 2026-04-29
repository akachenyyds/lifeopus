"""API routes for settings (user preferences and planning rules)."""

from fastapi import APIRouter
from pydantic import BaseModel

from backend.app.services.settings_service import SettingsService

router = APIRouter()
settings_service = SettingsService()


class PreferenceUpdate(BaseModel):
    key: str
    value: str


class RuleCreate(BaseModel):
    rule_name: str
    rule_text: str
    priority: int = 5


class RuleToggle(BaseModel):
    enabled: bool


@router.get("/settings/preferences")
async def get_preferences():
    """Get all user preferences."""
    return settings_service.get_all_preferences()


@router.put("/settings/preferences")
async def set_preference(pref: PreferenceUpdate):
    """Set a user preference (upsert)."""
    settings_service.set_preference(pref.key, pref.value)
    return {"key": pref.key, "value": pref.value, "updated": True}


@router.get("/settings/rules")
async def list_rules():
    """List all planning rules."""
    return settings_service.list_rules()


@router.post("/settings/rules")
async def create_rule(rule: RuleCreate):
    """Create a new planning rule."""
    created = settings_service.add_rule(rule.rule_name, rule.rule_text, rule.priority)
    return {
        "id": created.id,
        "rule_name": created.rule_name,
        "rule_text": created.rule_text,
        "priority": created.priority,
        "enabled": created.enabled,
    }


@router.patch("/settings/rules/{rule_id}")
async def toggle_rule(rule_id: str, toggle: RuleToggle):
    """Enable or disable a planning rule."""
    success = settings_service.toggle_rule(rule_id, toggle.enabled)
    if not success:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"Rule {rule_id} not found")
    return {"rule_id": rule_id, "enabled": toggle.enabled}


@router.post("/settings/seed")
async def seed_defaults():
    """Seed default preferences and rules (first-run setup)."""
    settings_service.seed_defaults()
    return {"message": "Default preferences and rules seeded."}
