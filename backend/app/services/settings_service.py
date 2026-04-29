"""Settings service — manages user preferences and planning rules."""

import uuid
from datetime import datetime

from sqlmodel import select

from backend.app.database import get_session
from backend.app.models.preference import PlanningRule, UserPreference


class SettingsService:
    """Manages user preferences and planning rules in the database."""

    # --- User Preferences ---

    def get_preference(self, key: str, default: str = "") -> str:
        """Get a single preference value."""
        with get_session() as session:
            query = select(UserPreference).where(UserPreference.key == key)
            pref = session.exec(query).first()
            return pref.value if pref else default

    def set_preference(self, key: str, value: str) -> None:
        """Set a preference value (upsert)."""
        with get_session() as session:
            query = select(UserPreference).where(UserPreference.key == key)
            pref = session.exec(query).first()
            if pref:
                pref.value = value
                pref.updated_at = datetime.now().isoformat()
            else:
                pref = UserPreference(
                    id=f"pref_{uuid.uuid4().hex[:8]}",
                    key=key,
                    value=value,
                )
            session.add(pref)
            session.commit()

    def get_all_preferences(self) -> dict[str, str]:
        """Get all preferences as a dict."""
        with get_session() as session:
            prefs = session.exec(select(UserPreference)).all()
            return {p.key: p.value for p in prefs}

    def get_preferences_for_planning(self) -> dict:
        """Get preferences formatted for the planning engine.

        All numeric values are type-guarded — bad strings fall back to defaults.
        """
        prefs = self.get_all_preferences()

        def safe_int(key: str, default: int) -> int:
            try:
                return int(prefs.get(key, str(default)))
            except (ValueError, TypeError):
                return default

        def safe_float(key: str, default: float) -> float:
            try:
                return float(prefs.get(key, str(default)))
            except (ValueError, TypeError):
                return default

        return {
            "wake_time": prefs.get("wake_time", "07:00"),
            "sleep_time": prefs.get("sleep_time", "00:00"),
            "max_deep_work_blocks": safe_int("max_deep_work_blocks", 3),
            "buffer_minutes": safe_int("buffer_minutes", 15),
            "planning_capacity_ratio": safe_float("planning_capacity_ratio", 0.75),
        }

    # --- Planning Rules ---

    def add_rule(self, rule_name: str, rule_text: str, priority: int = 5) -> PlanningRule:
        """Add a new planning rule."""
        rule = PlanningRule(
            id=f"rule_{uuid.uuid4().hex[:8]}",
            rule_name=rule_name,
            rule_text=rule_text,
            priority=priority,
        )
        with get_session() as session:
            session.add(rule)
            session.commit()
            session.refresh(rule)
        return rule

    def get_active_rules(self) -> list[str]:
        """Get active rule texts, sorted by priority."""
        with get_session() as session:
            query = (
                select(PlanningRule)
                .where(PlanningRule.enabled == True)
                .order_by(PlanningRule.priority.desc())  # type: ignore
            )
            rules = session.exec(query).all()
            return [r.rule_text for r in rules]

    def list_rules(self) -> list[dict]:
        """List all rules with metadata."""
        with get_session() as session:
            rules = session.exec(select(PlanningRule)).all()
            return [
                {
                    "id": r.id,
                    "rule_name": r.rule_name,
                    "rule_text": r.rule_text,
                    "priority": r.priority,
                    "enabled": r.enabled,
                }
                for r in rules
            ]

    def toggle_rule(self, rule_id: str, enabled: bool) -> bool:
        """Enable/disable a rule."""
        with get_session() as session:
            rule = session.get(PlanningRule, rule_id)
            if not rule:
                return False
            rule.enabled = enabled
            session.add(rule)
            session.commit()
        return True

    # --- Seed defaults ---

    def seed_defaults(self) -> None:
        """Seed default preferences and rules if DB is empty."""
        prefs = self.get_all_preferences()
        if not prefs:
            defaults = {
                "wake_time": "07:00",
                "sleep_time": "00:00",
                "max_deep_work_blocks": "3",
                "buffer_minutes": "15",
                "planning_capacity_ratio": "0.75",
                "preferred_study_style": "self_study_first",
                "distractor_apps": "Douyin,Bilibili",
            }
            for k, v in defaults.items():
                self.set_preference(k, v)

        rules = self.list_rules()
        if not rules:
            default_rules = [
                ("DDL优先", "DDL 今天到期的任务必须最先安排。", 10),
                ("深度工作限制", "每天最多 3 个深度工作块。", 9),
                ("深度工作间隔", "深度工作块之间必须留 15 分钟缓冲。", 8),
                ("课前准备", "专业课尽量提前 20 分钟到教室。", 7),
                ("晚间限制", "凌晨 2 点后不安排高强度数学学习。", 6),
                ("容量保护", "每日计划任务总时长不超过可用时间的 75%。", 8),
            ]
            for name, text, pri in default_rules:
                self.add_rule(name, text, pri)
