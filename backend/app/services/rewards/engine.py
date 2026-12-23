"""Read verified evidence, award points once, and move tiers up."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.domain.audit import write_audit
from app.models.entities import User
from app.models.reward_entities import (
    LoyaltyMilestone,
    MissionProgress,
    RewardCampaign,
    RewardMission,
    RewardRule,
    RewardSettings,
    RewardTierHistory,
    RewardTransaction,
)
from app.services.auth_service import role_codes_for
from app.services.rewards import ledger
from app.services.rewards.common import COUNTED_METRICS, METRICS, account_for, aware, can_earn, tables_ready, tier_rank, tiers_for, utcnow
from app.services.rewards.evidence import Evidence, collect, refresh_chain_cache, tenure

logger = logging.getLogger(__name__)
_LOCK_KEY = 7340040


@dataclass
class Award:
    source_key: str
    points: int
    description: str
    evidence: Evidence
    source_type: str
    campaign_id: object = None
    # True when it happened before Rewards started, so it pays only if history was approved.
    historic: bool = False


@dataclass
class MissionState:
    mission: RewardMission
    period_key: str
    progress: int
    award: Award | None


def tick(db: Session, *, lookup=None, now: datetime | None = None) -> int:
    """One pass over every live organization. Safe to call from several workers at once."""
    if not tables_ready(db):
        return 0
    live = db.scalars(select(RewardSettings).where(RewardSettings.enabled.is_(True))).all()
    for settings in live:
        refresh_chain_cache(db, settings.organization_id, lookup=lookup)
    if not live or not db.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": _LOCK_KEY}):
        return 0
    from app.services.rewards.store import expire_vouchers

    awarded = 0
    for settings in live:
        for user in db.scalars(select(User).where(User.organization_id == settings.organization_id, User.is_active.is_(True))).all():
            try:
                with db.begin_nested():
                    awarded += process_user(db, user, settings, now=now)
            except Exception:
                # One bad record must not stop everyone else's rewards.
                logger.exception("reward_user_failed user=%s", user.id)
        expire_vouchers(db, settings.organization_id)
    return awarded


def process_user(db: Session, user: User, settings: RewardSettings, *, now: datetime | None = None) -> int:
    now = now or utcnow()
    if not settings.enabled or not can_earn(role_codes_for(db, user.id)):
        return 0
    account = account_for(db, user, lock=True)
    if account.suspended:
        return 0
    facts = collect(db, user)
    awarded = 0
    for award in one_time_awards(db, user, settings, facts, now):
        if not award.historic and _pay(db, user, award) is not None:
            awarded += 1
    for state in mission_states(db, user, settings, facts, now):
        awarded += _save_mission(db, user, state, now)
    _promote(db, user, facts, now)
    return awarded


def one_time_awards(db: Session, user: User, settings: RewardSettings, facts: dict[str, list[Evidence]], now: datetime) -> list[Award]:
    """Every rule and milestone this login currently qualifies for, whether or not it was already paid."""
    awards = []
    for rule in db.scalars(select(RewardRule).where(RewardRule.organization_id == user.organization_id, RewardRule.active.is_(True), RewardRule.points > 0)):
        rows = facts.get(rule.metric, [])
        if rule.metric in COUNTED_METRICS:
            rows = _since_start(rows, settings)
        if len(rows) < rule.threshold:
            continue
        proof = rows[rule.threshold - 1]
        awards.append(Award(f"rule:{rule.code}:{user.id}", int(rule.points), rule.name, proof, "rule", historic=_historic(settings, proof.at)))
    _, reached = tenure(user.created_at, facts["active_days"], now)
    for milestone in db.scalars(
        select(LoyaltyMilestone).where(
            LoyaltyMilestone.organization_id == user.organization_id, LoyaltyMilestone.active.is_(True), LoyaltyMilestone.points > 0
        )
    ):
        at = reached(milestone.days)
        if at is None:
            continue
        awards.append(
            Award(
                f"milestone:{milestone.days}:{user.id}",
                int(milestone.points),
                f"{milestone.name} ({milestone.days} days)",
                Evidence(at, str(milestone.id), "milestone"),
                "milestone",
                historic=_historic(settings, at),
            )
        )
    return awards


def mission_states(db: Session, user: User, settings: RewardSettings, facts: dict[str, list[Evidence]], now: datetime) -> list[MissionState]:
    tiers = tiers_for(db, user.organization_id)
    rank = tier_rank(tiers, account_for(db, user).tier_code)
    campaigns = {row.id: row for row in db.scalars(select(RewardCampaign).where(RewardCampaign.organization_id == user.organization_id))}
    states = []
    for mission in db.scalars(select(RewardMission).where(RewardMission.organization_id == user.organization_id, RewardMission.status == "active")):
        if not is_open(mission, now) or tier_rank(tiers, mission.min_tier) > rank:
            continue
        campaign = campaigns.get(mission.campaign_id)
        if mission.campaign_id and (campaign is None or not campaign_open(campaign, now)):
            continue
        key, opened, closes = period_window(mission.period, now)
        opened = max([moment for moment in (opened, aware(mission.starts_at)) if moment], default=None)
        rows = facts.get(mission.metric, [])
        if mission.metric in COUNTED_METRICS or mission.period != "once":
            rows = [row for row in _since_start(rows, settings) if (opened is None or row.at >= opened) and (closes is None or row.at < closes)]
        award = None
        if len(rows) >= mission.target:
            proof = rows[mission.target - 1]
            award = Award(
                f"mission:{mission.id}:{user.id}:{key}",
                int(mission.points),
                f"Mission: {mission.name}",
                proof,
                "mission",
                campaign_id=mission.campaign_id,
                historic=_historic(settings, proof.at) or (opened is not None and proof.at < opened),
            )
        states.append(MissionState(mission, key, min(len(rows), mission.target), award))
    return states


def is_open(row, now: datetime) -> bool:
    return (row.starts_at is None or aware(row.starts_at) <= now) and (row.ends_at is None or aware(row.ends_at) > now)


def campaign_open(campaign: RewardCampaign, now: datetime) -> bool:
    return campaign.status == "active" and is_open(campaign, now)


def period_window(period: str, now: datetime) -> tuple[str, datetime | None, datetime | None]:
    day = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "daily":
        return day.strftime("%Y-%m-%d"), day, day + timedelta(days=1)
    if period == "weekly":
        monday = day - timedelta(days=day.weekday())
        year, week, _ = monday.isocalendar()
        return f"{year}-W{week:02d}", monday, monday + timedelta(days=7)
    if period == "monthly":
        first = day.replace(day=1)
        return first.strftime("%Y-%m"), first, (first + timedelta(days=32)).replace(day=1)
    return "once", None, None


def _historic(settings: RewardSettings, at: datetime) -> bool:
    if settings.include_history:
        return False
    return settings.starts_at is None or aware(at) < aware(settings.starts_at)


def _since_start(rows: list[Evidence], settings: RewardSettings) -> list[Evidence]:
    if settings.include_history or settings.starts_at is None:
        return rows
    return [row for row in rows if row.at >= aware(settings.starts_at)]


def _pay(db: Session, user: User, award: Award) -> RewardTransaction | None:
    if award.points <= 0 or not _campaign_has_room(db, award):
        return None
    # A deposit proof belongs to the deposit rule. Reusing it elsewhere would trip the one-payment-one-login index.
    key = award.evidence.key if award.source_type == "rule" else ""
    return ledger.post(
        db,
        user,
        kind="earn",
        points=award.points,
        source_key=award.source_key,
        evidence_key=key,
        source_type=award.evidence.kind,
        source_ref=award.evidence.ref,
        description=award.description,
        campaign_id=award.campaign_id,
        occurred_at=award.evidence.at,
    )


def _campaign_has_room(db: Session, award: Award) -> bool:
    if award.campaign_id is None:
        return True
    campaign = db.scalar(select(RewardCampaign).where(RewardCampaign.id == award.campaign_id).with_for_update())
    return campaign_points_used(db, award.campaign_id) + award.points <= campaign.budget_points


def campaign_points_used(db: Session, campaign_id) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(RewardTransaction.points), 0)).where(
                RewardTransaction.campaign_id == campaign_id, RewardTransaction.kind.in_(("earn", "reversal"))
            )
        )
        or 0
    )


def _save_mission(db: Session, user: User, state: MissionState, now: datetime) -> int:
    row = db.scalar(
        select(MissionProgress).where(
            MissionProgress.mission_id == state.mission.id, MissionProgress.user_id == user.id, MissionProgress.period_key == state.period_key
        )
    )
    if row is None:
        row = MissionProgress(organization_id=user.organization_id, mission_id=state.mission.id, user_id=user.id, period_key=state.period_key)
        db.add(row)
    if row.completed_at is not None and row.transaction_id is not None:
        return 0
    row.progress = state.progress
    row.target = state.mission.target
    paid = None
    if state.award is not None:
        if state.award.historic:
            row.completed_at = state.award.evidence.at
        else:
            paid = _pay(db, user, state.award)
            if paid is not None:
                row.completed_at = now
                row.transaction_id = paid.id
    db.flush()
    return 1 if paid is not None else 0


def standing(db: Session, user: User, facts: dict[str, list[Evidence]], now: datetime) -> dict:
    account = account_for(db, user)
    days, _ = tenure(user.created_at, facts["active_days"], now)
    return {"tenure_days": days, "lifetime_points": int(account.lifetime_earned), "activities": ledger.completed_activities(db, user.id)}


def _promote(db: Session, user: User, facts: dict[str, list[Evidence]], now: datetime) -> None:
    """Tiers only move up here. Withdrawing, or holding less, never lowers one."""
    tiers = tiers_for(db, user.organization_id)
    account = account_for(db, user)
    held = standing(db, user, facts, now)
    earned = [
        tier
        for tier in tiers
        if held["tenure_days"] >= tier.min_tenure_days
        and held["lifetime_points"] >= tier.min_lifetime_points
        and held["activities"] >= tier.min_activities
    ]
    if not earned or earned[-1].rank <= tier_rank(tiers, account.tier_code):
        return
    before, account.tier_code = account.tier_code, earned[-1].code
    db.add(RewardTierHistory(organization_id=user.organization_id, user_id=user.id, from_code=before, to_code=account.tier_code, reason="Requirements met"))
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_type="system",
        action="reward_tier_changed",
        entity_type="reward_account",
        entity_id=str(account.id),
        before={"tier": before},
        after={"tier": account.tier_code, **held},
    )
    db.flush()


def dry_run(db: Session, settings: RewardSettings, *, now: datetime | None = None) -> dict:
    """What would be awarded if Rewards ran now. Writes nothing."""
    now = now or utcnow()
    preview = RewardSettings(organization_id=settings.organization_id, enabled=True, starts_at=settings.starts_at or now, include_history=settings.include_history)
    people = []
    for user in db.scalars(select(User).where(User.organization_id == settings.organization_id, User.is_active.is_(True)).order_by(User.email)):
        roles = role_codes_for(db, user.id)
        if not can_earn(roles):
            continue
        paid = set(db.scalars(select(RewardTransaction.source_key).where(RewardTransaction.user_id == user.id)))
        awards = [award for award in one_time_awards(db, user, preview, collect(db, user), now) if award.source_key not in paid]
        due = [award for award in awards if not award.historic]
        past = [award for award in awards if award.historic]
        people.append(
            {
                "user_id": str(user.id),
                "email": user.email,
                "due_points": sum(award.points for award in due),
                "due": [award.description for award in due],
                "history_points": sum(award.points for award in past),
                "history": [award.description for award in past],
            }
        )
    return {
        "people": people,
        "due_points": sum(row["due_points"] for row in people),
        "history_points": sum(row["history_points"] for row in people),
        "note": "Missions are not included. History points are paid only if history is approved.",
        "metrics": METRICS,
    }
