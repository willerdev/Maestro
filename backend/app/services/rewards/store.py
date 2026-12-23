from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.domain.audit import write_audit
from app.models.entities import User
from app.models.reward_entities import RewardAllocation, RewardCampaign, RewardCatalogItem, RewardRedemption, RewardSettings
from app.services.rewards import ledger
from app.services.rewards.common import RewardError, account_for, aware, can_earn, tier_rank, tiers_for, utcnow
from app.services.rewards.engine import campaign_open

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
FUNDING_SOURCES = {
    "realized_platform_revenue": "Realized platform revenue",
    "promotional_budget": "Funded promotional budget",
}


def _voucher() -> str:
    return "MR-" + "-".join("".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3))


def _sum(db: Session, column, *where) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(column), 0)).where(*where)) or 0)


def reserve(db: Session, settings: RewardSettings) -> dict:
    """Reward money in whole cents. An expired voucher still counts as spent, because it may have been used."""
    org = settings.organization_id
    live = (RewardRedemption.organization_id == org, RewardRedemption.status != "cancelled")
    allocated = _sum(db, RewardAllocation.amount_cents, RewardAllocation.organization_id == org)
    committed = _sum(db, RewardRedemption.cost_cents, *live)
    outstanding = _sum(db, RewardRedemption.cost_cents, RewardRedemption.organization_id == org, RewardRedemption.status == "pending")
    month = _sum(db, RewardRedemption.cost_cents, *live, RewardRedemption.created_at >= _month_start())
    expired = _sum(db, RewardRedemption.cost_cents, RewardRedemption.organization_id == org, RewardRedemption.status == "expired")
    return {
        "allocated_cents": allocated,
        "committed_cents": committed,
        "outstanding_cents": outstanding,
        "delivered_cents": committed - outstanding,
        "expired_cents": expired,
        "available_cents": allocated - committed,
        "monthly_budget_cents": int(settings.monthly_budget_cents),
        "month_used_cents": month,
    }


def _month_start() -> datetime:
    return datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def blocked_reason(db: Session, item: RewardCatalogItem, user: User, account, tiers, money: dict, now: datetime) -> str:
    """Why this login cannot redeem the item right now, or an empty string."""
    if account.suspended:
        return "Rewards are paused on this login. Contact support."
    if not item.active or (item.starts_at and aware(item.starts_at) > now) or (item.expires_at and aware(item.expires_at) <= now):
        return "Not available"
    if tier_rank(tiers, item.min_tier) > tier_rank(tiers, account.tier_code):
        name = next((tier.name for tier in tiers if tier.code == item.min_tier), item.min_tier)
        return f"Needs {name} membership"
    if item.stock is not None and item.stock <= 0:
        return "Out of stock"
    taken = db.scalar(
        select(func.count())
        .select_from(RewardRedemption)
        .where(RewardRedemption.user_id == user.id, RewardRedemption.item_id == item.id, RewardRedemption.status != "cancelled")
    )
    if item.per_user_limit and int(taken or 0) >= item.per_user_limit:
        return "You have reached the limit for this reward"
    campaign = db.get(RewardCampaign, item.campaign_id) if item.campaign_id else None
    if item.campaign_id and (campaign is None or not campaign_open(campaign, now)):
        return "This campaign is not running"
    if item.cost_cents > 0:
        if money["available_cents"] < item.cost_cents or money["monthly_budget_cents"] - money["month_used_cents"] < item.cost_cents:
            return "Temporarily unavailable"
        if campaign is not None and campaign_cost_used(db, campaign.id) + item.cost_cents > campaign.budget_cents:
            return "Temporarily unavailable"
    if account.balance < item.points:
        return f"Needs {item.points - account.balance:,} more points"
    return ""


def campaign_cost_used(db: Session, campaign_id) -> int:
    return _sum(db, RewardRedemption.cost_cents, RewardRedemption.campaign_id == campaign_id, RewardRedemption.status != "cancelled")


def redeem(db: Session, user: User, roles: list[str], item_id, request_key: str, ip: str) -> RewardRedemption:
    key = str(request_key or "").strip()
    if not 8 <= len(key) <= 80:
        raise RewardError(400, "Send a unique request key with each redemption")
    # The settings row is locked first by every redemption, so the shared budget cannot be overspent
    # and two redemptions always take their locks in the same order.
    settings = db.scalar(select(RewardSettings).where(RewardSettings.organization_id == user.organization_id).with_for_update())
    if settings is None or not settings.enabled:
        raise RewardError(404, "Maestro Rewards is not available yet")
    if not can_earn(roles):
        raise RewardError(403, "Staff logins cannot redeem rewards")
    account = account_for(db, user, lock=True)
    done = db.scalar(select(RewardRedemption).where(RewardRedemption.user_id == user.id, RewardRedemption.request_key == key))
    if done is not None:
        if done.item_id != item_id:
            raise RewardError(409, "That request key was already used for a different reward")
        return done
    item = db.scalar(
        select(RewardCatalogItem)
        .where(RewardCatalogItem.id == item_id, RewardCatalogItem.organization_id == user.organization_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if item is None:
        raise RewardError(404, "That reward was not found")
    reason = blocked_reason(db, item, user, account, tiers_for(db, user.organization_id), reserve(db, settings), utcnow())
    if reason:
        raise RewardError(409, reason)
    row = RewardRedemption(
        organization_id=user.organization_id,
        user_id=user.id,
        item_id=item.id,
        item_name=item.name,
        request_key=key,
        points=item.points,
        cost_cents=item.cost_cents,
        voucher_code=_voucher(),
        campaign_id=item.campaign_id,
        status="pending",
    )
    db.add(row)
    if item.stock is not None:
        item.stock -= 1
    db.flush()
    ledger.post(
        db,
        user,
        kind="redeem",
        points=-int(item.points),
        source_key=f"redeem:{row.id}",
        source_type="redemption",
        source_ref=str(row.id),
        description=f"Redeemed: {item.name}",
        actor_user_id=user.id,
    )
    _audit(db, user, user.organization_id, "reward_redeemed", row, {"item": item.code, "points": item.points, "cost_cents": item.cost_cents}, ip)
    return row


def settle(db: Session, actor: User, redemption_id, action: str, note: str, ip: str) -> RewardRedemption:
    """Move a voucher through the queue: fulfil it, mark it used, or cancel it and return the points."""
    query = select(RewardRedemption).where(RewardRedemption.id == redemption_id, RewardRedemption.organization_id == actor.organization_id)
    row = db.scalar(query)
    if row is None:
        raise RewardError(404, "That redemption was not found")
    # Account before redemption, the same order the processor uses, so the two cannot deadlock.
    account_for(db, db.get(User, row.user_id), lock=True)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True))
    allowed = {"fulfil": {"pending"}, "use": {"fulfilled"}, "cancel": {"pending", "fulfilled"}}
    if action not in allowed:
        raise RewardError(400, "Choose fulfil, use or cancel")
    if row.status not in allowed[action]:
        raise RewardError(409, f"A {row.status} redemption cannot be changed that way")
    text = str(note or "").strip()[:500]
    before = row.status
    if action == "fulfil":
        if not text:
            raise RewardError(400, "Say how the reward was delivered")
        item = db.get(RewardCatalogItem, row.item_id)
        row.status = "fulfilled"
        row.fulfilled_at = utcnow()
        row.expires_at = row.fulfilled_at + timedelta(days=item.voucher_days) if item.voucher_days else None
    elif action == "use":
        row.status = "used"
    else:
        if not text:
            raise RewardError(400, "A reason is required")
        row.status = "cancelled"
        ledger.post(
            db,
            db.get(User, row.user_id),
            kind="refund",
            points=int(row.points),
            source_key=f"refund:{row.id}",
            source_type="redemption",
            source_ref=str(row.id),
            description=f"Returned: {row.item_name}",
            reason=text,
            actor_user_id=actor.id,
        )
        db.execute(
            update(RewardCatalogItem)
            .where(RewardCatalogItem.id == row.item_id, RewardCatalogItem.stock.is_not(None))
            .values(stock=RewardCatalogItem.stock + 1)
        )
    if text:
        row.note = text
    db.flush()
    _audit(db, actor, actor.organization_id, f"reward_redemption_{row.status}", row, {"from": before, "status": row.status, "note": text}, ip)
    return row


def expire_vouchers(db: Session, organization_id) -> int:
    rows = db.scalars(
        select(RewardRedemption).where(
            RewardRedemption.organization_id == organization_id,
            RewardRedemption.status == "fulfilled",
            RewardRedemption.expires_at.is_not(None),
            RewardRedemption.expires_at <= utcnow(),
        )
    ).all()
    for row in rows:
        row.status = "expired"
    db.flush()
    return len(rows)


def allocate(db: Session, actor: User, settings: RewardSettings, amount_cents: int, source_kind: str, source_ref: str, note: str, ip: str) -> RewardAllocation:
    """Record money set aside for rewards. This is bookkeeping only and moves nothing in any wallet."""
    if source_kind not in FUNDING_SOURCES:
        raise RewardError(400, "Rewards can only be funded from realized platform revenue or a promotional budget")
    reference = str(source_ref or "").strip()
    if len(reference) < 4:
        raise RewardError(400, "Add a reference that shows where the money came from")
    if amount_cents == 0:
        raise RewardError(400, "Enter an amount")
    db.scalar(select(RewardSettings).where(RewardSettings.id == settings.id).with_for_update())
    if amount_cents < 0 and reserve(db, settings)["available_cents"] + amount_cents < 0:
        raise RewardError(409, "That would leave issued rewards without funding")
    row = RewardAllocation(
        organization_id=actor.organization_id,
        amount_cents=amount_cents,
        source_kind=source_kind,
        source_ref=reference[:200],
        note=str(note or "").strip()[:500],
        created_by=actor.id,
    )
    db.add(row)
    db.flush()
    _audit(db, actor, actor.organization_id, "reward_budget_allocated", row, {"amount_cents": amount_cents, "source": source_kind, "ref": reference}, ip)
    return row


def _audit(db: Session, actor: User, organization_id, action: str, row, after: dict, ip: str) -> None:
    write_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action=action,
        entity_type=row.__tablename__,
        entity_id=str(row.id),
        after=after,
        ip_address=ip,
    )
