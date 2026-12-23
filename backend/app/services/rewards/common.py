from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.domain.rbac import allows
from app.models.entities import User
from app.models.reward_entities import RewardAccount, RewardSettings, RewardTier

# Everything Rewards can measure. Deposit size, trade count, volume, profit and capital held are
# deliberately absent, so no rule or mission can be built on them.
METRICS = {
    "security_verified": "Security verification",
    "onboarding_complete": "Onboarding",
    "first_deposit": "First verified deposit",
    "first_withdrawal": "First verified withdrawal",
    "bot_active_days": "Trading bot active days",
    "services_used": "Eligible services used",
    "lessons_completed": "Lessons completed",
    "active_days": "Days signed in",
}
# Money movements can earn a one-time rule, but a mission must never push someone to move money.
MISSION_METRICS = set(METRICS) - {"first_deposit", "first_withdrawal"}
# Metrics that count up over time. The rest are facts about the first time something happened.
COUNTED_METRICS = {"bot_active_days", "lessons_completed", "active_days"}
PERIODS = {"daily", "weekly", "monthly", "once"}
STAFF_ROLES = {"SUPER_ADMIN", "ADMIN"}


class RewardError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail
        super().__init__(detail)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def iso(value: datetime | None) -> str:
    return aware(value).isoformat() if value else ""


def tables_ready(db: Session) -> bool:
    """False on a host whose database has not had the rewards migration yet."""
    return db.scalar(text("SELECT to_regclass('reward_settings')")) is not None


def read_settings(db: Session, organization_id) -> RewardSettings | None:
    if not tables_ready(db):
        return None
    return db.scalar(select(RewardSettings).where(RewardSettings.organization_id == organization_id))


def can_earn(roles: list[str]) -> bool:
    """Staff run the programme, so they cannot collect from it."""
    return allows(roles, "rewards.read") and not STAFF_ROLES.intersection(roles)


def is_visible(db: Session, user: User, roles: list[str]) -> bool:
    settings = read_settings(db, user.organization_id)
    return bool(settings and settings.enabled and can_earn(roles))


def account_for(db: Session, user: User, *, lock: bool = False) -> RewardAccount:
    from sqlalchemy.dialects.postgresql import insert

    query = select(RewardAccount).where(RewardAccount.user_id == user.id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if row is None:
        db.execute(
            insert(RewardAccount)
            .values(organization_id=user.organization_id, user_id=user.id)
            .on_conflict_do_nothing(index_elements=["user_id"])
        )
        row = db.scalar(query)
    return row


def tiers_for(db: Session, organization_id) -> list[RewardTier]:
    return list(db.scalars(select(RewardTier).where(RewardTier.organization_id == organization_id).order_by(RewardTier.rank)).all())


def tier_rank(tiers: list[RewardTier], code: str) -> int:
    return next((row.rank for row in tiers if row.code == code), 0)
