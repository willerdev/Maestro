from __future__ import annotations

import csv
import io
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.domain.audit import write_audit
from app.models.entities import AssetTransfer, User
from app.models.entities import Session as AuthSession
from app.models.reward_entities import (
    LoyaltyMilestone,
    RewardAccount,
    RewardAllocation,
    RewardCampaign,
    RewardCatalogItem,
    RewardMission,
    RewardPayoutProof,
    RewardRedemption,
    RewardRule,
    RewardSettings,
    RewardTier,
    RewardTransaction,
)
from app.services.auth_service import role_codes_for
from app.services.rewards import ledger
from app.services.rewards.common import METRICS, MISSION_METRICS, PERIODS, RewardError, account_for, can_earn, iso, tables_ready, utcnow
from app.services.rewards.engine import campaign_points_used
from app.services.rewards.evidence import chain_success, unproven_withdrawals
from app.services.rewards.gates import launch_gates
from app.services.rewards.seed import ensure_settings
from app.services.rewards.store import campaign_cost_used, reserve

MAX_ADJUSTMENT = 100_000
# TRC20 payouts arrive less the network fee.
_FEE_ALLOWANCE = Decimal("5")
KINDS = {
    "rules": RewardRule,
    "tiers": RewardTier,
    "milestones": LoyaltyMilestone,
    "missions": RewardMission,
    "catalog": RewardCatalogItem,
    "campaigns": RewardCampaign,
}


def _audit(db: Session, actor: User, action: str, entity: str, entity_id, after: dict, ip: str, before: dict | None = None) -> None:
    write_audit(
        db,
        organization_id=actor.organization_id,
        actor_user_id=actor.id,
        action=action,
        entity_type=entity,
        entity_id=str(entity_id),
        before=before,
        after=after,
        ip_address=ip,
    )


def _reason(value: str) -> str:
    text = str(value or "").strip()
    if len(text) < 5:
        raise RewardError(400, "Give a reason of at least 5 characters")
    return text[:500]


def _member(db: Session, actor: User, user_id) -> User:
    target = db.get(User, user_id)
    if target is None or target.organization_id != actor.organization_id:
        raise RewardError(404, "User not found")
    return target


def settings_for(db: Session, actor: User) -> RewardSettings:
    if not tables_ready(db):
        raise RewardError(503, "The rewards migration has not run on this database")
    return ensure_settings(db, actor.organization_id)


def settings_body(db: Session, settings: RewardSettings) -> dict:
    return {
        "enabled": settings.enabled,
        "starts_at": iso(settings.starts_at),
        "include_history": settings.include_history,
        "monthly_budget_cents": int(settings.monthly_budget_cents),
        "point_cost_micros": int(settings.point_cost_micros),
        "backup_ref": settings.backup_ref,
        "shared_secret_confirmed": settings.shared_secret_confirmed,
        "gates": launch_gates(db, settings),
        "budget": reserve(db, settings),
        "metrics": METRICS,
        "mission_metrics": sorted(MISSION_METRICS),
        "periods": sorted(PERIODS),
    }


def save_settings(db: Session, actor: User, values: dict, ip: str) -> dict:
    settings = settings_for(db, actor)
    before = {name: getattr(settings, name) for name in values}
    turning_on = bool(values.pop("enabled", settings.enabled)) and not settings.enabled
    for name, value in values.items():
        setattr(settings, name, value)
    db.flush()
    if turning_on:
        waiting = [gate["label"] for gate in launch_gates(db, settings) if not gate["passed"]]
        if waiting:
            raise RewardError(409, "Rewards cannot be switched on yet. Still open: " + "; ".join(waiting) + ".")
        settings.enabled = True
        settings.starts_at = settings.starts_at or utcnow()
    db.flush()
    _audit(db, actor, "reward_settings_saved", "reward_settings", settings.id, {name: getattr(settings, name) for name in before}, ip, before)
    return settings_body(db, settings)


def switch_off(db: Session, actor: User, ip: str) -> dict:
    """Stopping is always allowed. Balances, vouchers and history stay as they are."""
    settings = settings_for(db, actor)
    was, settings.enabled = settings.enabled, False
    db.flush()
    _audit(db, actor, "reward_settings_saved", "reward_settings", settings.id, {"enabled": False}, ip, {"enabled": was})
    return settings_body(db, settings)


def row_body(row) -> dict:
    body = {}
    for column in row.__table__.columns:
        value = getattr(row, column.key)
        if column.key == "organization_id":
            continue
        if isinstance(value, datetime):
            value = iso(value)
        elif value is not None and not isinstance(value, (bool, int, str, list, dict)):
            value = str(value)
        body[column.key] = value
    return body


def list_rows(db: Session, actor: User, kind: str) -> list[dict]:
    settings_for(db, actor)
    model = KINDS[kind]
    order = {"tiers": RewardTier.rank, "milestones": LoyaltyMilestone.days, "catalog": RewardCatalogItem.points}.get(kind, getattr(model, "name"))
    rows = []
    for row in db.scalars(select(model).where(model.organization_id == actor.organization_id).order_by(order)):
        body = row_body(row)
        if kind == "campaigns":
            body["points_used"] = campaign_points_used(db, row.id)
            body["cost_used_cents"] = campaign_cost_used(db, row.id)
        rows.append(body)
    return rows


def save_row(db: Session, actor: User, kind: str, row_id, values: dict, ip: str) -> dict:
    """Create or edit one configuration row. `values` has already been checked for type and range."""
    settings_for(db, actor)
    model = KINDS[kind]
    row = None
    if row_id is not None:
        row = db.get(model, row_id)
        if row is None or row.organization_id != actor.organization_id:
            raise RewardError(404, "That item was not found")
    if row is None and kind == "tiers":
        raise RewardError(400, "Maestro Rewards has five fixed levels. Edit an existing one.")
    before = row_body(row) if row is not None else None
    if row is not None:
        # Codes and milestone days identify what was already paid. Changing one would pay everybody again.
        for name in ("code", "days"):
            if name in values and hasattr(row, name) and values[name] != getattr(row, name):
                raise RewardError(400, "That identifier cannot change. Pause this item and create a new one.")
    _check(db, actor, kind, values, row)
    if row is None:
        row = model(organization_id=actor.organization_id)
        db.add(row)
    for name, value in values.items():
        setattr(row, name, value)
    db.flush()
    after = row_body(row)
    _audit(db, actor, f"reward_{kind}_saved", model.__tablename__, row.id, after, ip, before)
    return after


def _check(db: Session, actor: User, kind: str, values: dict, row) -> None:
    if kind == "rules" and values.get("metric") not in METRICS:
        raise RewardError(400, "Rewards cannot be based on deposit size, trade count, volume or profit. Choose a listed activity.")
    if kind == "missions":
        if values.get("metric") not in MISSION_METRICS:
            raise RewardError(400, "Missions cannot be based on deposits, withdrawals, trade count, volume or profit. Choose a listed activity.")
        if values.get("period") not in PERIODS:
            raise RewardError(400, "Choose daily, weekly, monthly or once")
    if kind in {"missions", "campaigns"} and values.get("status") not in {"active", "paused", "expired"}:
        raise RewardError(400, "Choose active, paused or expired")
    if values.get("starts_at") and values.get("ends_at") and values["ends_at"] <= values["starts_at"]:
        raise RewardError(400, "The end must be after the start")
    if values.get("campaign_id") is not None:
        campaign = db.get(RewardCampaign, values["campaign_id"])
        if campaign is None or campaign.organization_id != actor.organization_id:
            raise RewardError(400, "That campaign was not found")
    if values.get("min_tier") is not None:
        known = db.scalar(select(RewardTier.id).where(RewardTier.organization_id == actor.organization_id, RewardTier.code == values["min_tier"]))
        if known is None:
            raise RewardError(400, "That membership level was not found")
    unique = {"rules": "code", "catalog": "code", "milestones": "days"}.get(kind)
    if unique and row is None:
        model = KINDS[kind]
        if db.scalar(select(model.id).where(model.organization_id == actor.organization_id, getattr(model, unique) == values[unique])):
            raise RewardError(409, "That identifier is already in use")


def users(db: Session, actor: User, search: str = "", *, limit: int = 50, offset: int = 0) -> dict:
    settings_for(db, actor)
    query = (
        select(User, RewardAccount)
        .outerjoin(RewardAccount, RewardAccount.user_id == User.id)
        .where(User.organization_id == actor.organization_id)
        .order_by(User.email)
    )
    needle = str(search or "").strip()
    if needle:
        query = query.where(or_(User.email.icontains(needle, autoescape=True), User.full_name.icontains(needle, autoescape=True)))
    rows = db.execute(query.offset(max(0, offset)).limit(max(1, min(limit, 200)) + 1)).all()
    page = rows[: max(1, min(limit, 200))]
    return {"users": [_user_card(db, user, account) for user, account in page], "more": len(rows) > len(page)}


def _user_card(db: Session, user: User, account: RewardAccount | None) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "eligible": can_earn(role_codes_for(db, user.id)),
        "tier": account.tier_code if account else "BRONZE",
        "balance": int(account.balance) if account else 0,
        "lifetime_earned": int(account.lifetime_earned) if account else 0,
        "lifetime_redeemed": int(account.lifetime_redeemed) if account else 0,
        "suspended": bool(account and account.suspended),
        "suspended_reason": account.suspended_reason if account else "",
    }


def transactions(db: Session, actor: User, user_id=None, *, limit: int = 50, offset: int = 0) -> dict:
    settings_for(db, actor)
    limit = max(1, min(limit, 200))
    query = select(RewardTransaction, User.email).join(User, User.id == RewardTransaction.user_id).where(RewardTransaction.organization_id == actor.organization_id)
    if user_id is not None:
        query = query.where(RewardTransaction.user_id == user_id)
    rows = db.execute(query.order_by(RewardTransaction.created_at.desc(), RewardTransaction.id).offset(max(0, offset)).limit(limit + 1)).all()
    page = rows[:limit]
    undone = set(db.scalars(select(RewardTransaction.reverses_id).where(RewardTransaction.reverses_id.in_([row.id for row, _ in page]))))
    return {
        "items": [
            {
                **row_body(row),
                "email": email,
                "reversed": row.id in undone,
                "can_reverse": row.kind in {"earn", "adjust"} and row.id not in undone,
            }
            for row, email in page
        ],
        "more": len(rows) > limit,
    }


def adjust(db: Session, actor: User, user_id, points: int, reason: str, request_key: str, ip: str) -> dict:
    settings_for(db, actor)
    target = _member(db, actor, user_id)
    text = _reason(reason)
    if target.id == actor.id:
        raise RewardError(403, "You cannot adjust your own points")
    if not can_earn(role_codes_for(db, target.id)):
        raise RewardError(400, "Staff logins do not take part in Rewards")
    if points == 0 or abs(points) > MAX_ADJUSTMENT:
        raise RewardError(400, f"Enter between 1 and {MAX_ADJUSTMENT:,} points, as a plus or minus")
    account = account_for(db, target, lock=True)
    if points < 0 and account.balance + points < 0:
        raise RewardError(400, "That is more than this person has")
    row = ledger.post(
        db,
        target,
        kind="adjust",
        points=points,
        source_key=f"adjust:{request_key.strip()}",
        source_type="admin",
        source_ref=str(actor.id),
        description="Adjusted by an administrator",
        reason=text,
        actor_user_id=actor.id,
    )
    if row is None:
        raise RewardError(409, "That adjustment was already recorded")
    _audit(db, actor, "reward_adjusted", "reward_transaction", row.id, {"user_id": str(target.id), "points": points, "reason": text}, ip)
    return row_body(row)


def reverse(db: Session, actor: User, transaction_id, reason: str, ip: str) -> dict:
    settings_for(db, actor)
    text = _reason(reason)
    row = ledger.reverse(db, actor, transaction_id, text)
    _audit(db, actor, "reward_reversed", "reward_transaction", transaction_id, {"reversal_id": str(row.id), "points": int(row.points), "reason": text}, ip)
    return row_body(row)


def suspend(db: Session, actor: User, user_id, suspended: bool, reason: str, ip: str) -> dict:
    settings_for(db, actor)
    target = _member(db, actor, user_id)
    text = _reason(reason)
    account = account_for(db, target, lock=True)
    before = {"suspended": account.suspended, "reason": account.suspended_reason}
    account.suspended = suspended
    account.suspended_reason = text[:240] if suspended else ""
    db.flush()
    _audit(db, actor, "reward_suspended" if suspended else "reward_restored", "reward_account", account.id, {"suspended": suspended, "reason": text}, ip, before)
    return _user_card(db, target, account)


def redemptions(db: Session, actor: User, status: str = "") -> list[dict]:
    from app.services.rewards.views import redemption_card

    settings_for(db, actor)
    query = select(RewardRedemption, User.email).join(User, User.id == RewardRedemption.user_id).where(RewardRedemption.organization_id == actor.organization_id)
    if status:
        query = query.where(RewardRedemption.status == status)
    rows = db.execute(query.order_by(RewardRedemption.created_at.desc()).limit(200)).all()
    return [{**redemption_card(row), "email": email, "cost_cents": int(row.cost_cents)} for row, email in rows]


def allocations(db: Session, actor: User) -> list[dict]:
    settings_for(db, actor)
    rows = db.scalars(select(RewardAllocation).where(RewardAllocation.organization_id == actor.organization_id).order_by(RewardAllocation.created_at.desc()))
    return [row_body(row) for row in rows]


def analytics(db: Session, actor: User) -> dict:
    settings = settings_for(db, actor)
    org = actor.organization_id

    def points(*kinds: str) -> int:
        return int(
            db.scalar(
                select(func.coalesce(func.sum(RewardTransaction.points), 0)).where(
                    RewardTransaction.organization_id == org, RewardTransaction.kind.in_(kinds)
                )
            )
            or 0
        )

    outstanding = int(
        db.scalar(select(func.coalesce(func.sum(RewardAccount.balance), 0)).where(RewardAccount.organization_id == org, RewardAccount.balance > 0)) or 0
    )
    by_status = dict(
        db.execute(select(RewardRedemption.status, func.count()).where(RewardRedemption.organization_id == org).group_by(RewardRedemption.status)).all()
    )
    return {
        "points_issued": points("earn", "adjust", "reversal"),
        "points_redeemed": -points("redeem", "refund"),
        "points_outstanding": outstanding,
        "liability_cents": outstanding * int(settings.point_cost_micros) // 10_000,
        "members": dict(
            db.execute(select(RewardAccount.tier_code, func.count()).where(RewardAccount.organization_id == org).group_by(RewardAccount.tier_code)).all()
        ),
        "suspended": int(
            db.scalar(select(func.count()).select_from(RewardAccount).where(RewardAccount.organization_id == org, RewardAccount.suspended.is_(True))) or 0
        ),
        "redemptions": by_status,
        "budget": reserve(db, settings),
    }


def add_payout_proof(db: Session, actor: User, transfer_id, tx_hash: str, ip: str, *, lookup=None) -> dict:
    """Attach on-chain proof to a completed withdrawal. The withdrawal itself is not edited."""
    from app.services.tronscan_service import TronscanError, lookup_transaction

    settings_for(db, actor)
    transfer = db.get(AssetTransfer, transfer_id)
    if transfer is None or transfer.organization_id != actor.organization_id or transfer.direction != "withdraw":
        raise RewardError(404, "That withdrawal was not found")
    if transfer.status != "posted":
        raise RewardError(400, "Only completed withdrawals need proof")
    try:
        info = (lookup or lookup_transaction)(tx_hash)
    except TronscanError as exc:
        raise RewardError(exc.status, exc.detail) from exc
    if not chain_success(info):
        raise RewardError(400, "That is not a confirmed USDT transfer")
    if str(info.get("to_address") or "") != str(transfer.address or "") or not transfer.address:
        raise RewardError(400, "That transfer went to a different address")
    try:
        sent = Decimal(str(info.get("amount") or "0"))
    except InvalidOperation as exc:
        raise RewardError(400, "Tronscan did not return an amount") from exc
    if not transfer.amount - _FEE_ALLOWANCE <= sent <= transfer.amount or sent <= 0:
        raise RewardError(400, f"That transfer was for {sent} USDT, not {transfer.amount:f}")
    digest = str(info["tx_hash"])
    if db.scalar(select(RewardPayoutProof.id).where(or_(RewardPayoutProof.transfer_id == transfer.id, RewardPayoutProof.tx_hash == digest))):
        raise RewardError(409, "That withdrawal or transaction already has proof recorded")
    row = RewardPayoutProof(
        organization_id=actor.organization_id,
        transfer_id=transfer.id,
        tx_hash=digest,
        to_address=str(info["to_address"]),
        amount=format(sent, "f"),
        verified_by=actor.id,
    )
    db.add(row)
    db.flush()
    _audit(db, actor, "reward_payout_proven", "asset_transfer", transfer.id, {"tx_hash": digest, "amount": row.amount}, ip)
    return row_body(row)


def reconciliation(db: Session, actor: User) -> dict:
    """Compare the ledger with itself and with the records each award came from."""
    settings_for(db, actor)
    org = actor.organization_id
    undone = select(RewardTransaction.reverses_id).where(RewardTransaction.organization_id == org, RewardTransaction.reverses_id.is_not(None))
    lost = []
    awards = db.execute(
        select(RewardTransaction, User.email)
        .join(User, User.id == RewardTransaction.user_id)
        .where(
            RewardTransaction.organization_id == org,
            RewardTransaction.kind == "earn",
            RewardTransaction.source_type == "asset_transfer",
            RewardTransaction.id.not_in(undone),
        )
    ).all()
    transfers = {str(row.id): row for row in db.scalars(select(AssetTransfer).where(AssetTransfer.organization_id == org))} if awards else {}
    for row, email in awards:
        source = transfers.get(row.source_ref)
        if source is None or source.status != "posted" or source.user_id != row.user_id:
            lost.append({"transaction_id": str(row.id), "email": email, "description": row.description, "now": source.status if source else "missing"})
    shared_hashes = db.execute(
        select(AssetTransfer.provider_id, func.count(func.distinct(AssetTransfer.user_id)))
        .where(AssetTransfer.organization_id == org, AssetTransfer.direction == "deposit", func.length(AssetTransfer.provider_id) == 64)
        .group_by(AssetTransfer.provider_id)
        .having(func.count(func.distinct(AssetTransfer.user_id)) > 1)
    ).all()
    shared_ips = db.execute(
        select(AuthSession.ip_address, func.count(func.distinct(AuthSession.user_id)))
        .join(User, User.id == AuthSession.user_id)
        .where(User.organization_id == org, AuthSession.ip_address != "")
        .group_by(AuthSession.ip_address)
        .having(func.count(func.distinct(AuthSession.user_id)) >= 3)
    ).all()
    emails = dict(db.execute(select(User.id, User.email).where(User.organization_id == org)).all())
    return {
        "balance_drift": ledger.drift(db, org),
        "awards_without_source": lost,
        "shared_deposit_hashes": [{"tx_hash": value, "logins": count} for value, count in shared_hashes],
        "shared_ip_addresses": [{"ip": value, "logins": count} for value, count in shared_ips],
        "unproven_withdrawals": [
            {
                "id": str(row.id),
                "email": emails.get(row.user_id, ""),
                "amount": format(row.amount, "f"),
                "currency": row.currency,
                "address": row.address,
                "note": row.note,
                "created_at": iso(row.created_at),
            }
            for row in unproven_withdrawals(db, org)
        ],
    }


def export_csv(db: Session, actor: User, kind: str) -> str:
    settings_for(db, actor)
    org = actor.organization_id
    if kind == "users":
        head = ["email", "tier", "balance", "lifetime_earned", "lifetime_redeemed", "suspended"]
        query = select(User.email, RewardAccount).join(RewardAccount, RewardAccount.user_id == User.id).where(User.organization_id == org).order_by(User.email)
        rows = [[email, row.tier_code, row.balance, row.lifetime_earned, row.lifetime_redeemed, row.suspended] for email, row in db.execute(query)]
    elif kind == "ledger":
        head = ["created_at", "email", "kind", "points", "balance_after", "description", "reason", "source_type", "source_ref", "id"]
        query = (
            select(User.email, RewardTransaction)
            .join(RewardTransaction, RewardTransaction.user_id == User.id)
            .where(User.organization_id == org)
            .order_by(RewardTransaction.created_at)
        )
        rows = [
            [iso(row.created_at), email, row.kind, row.points, row.balance_after, row.description, row.reason, row.source_type, row.source_ref, row.id]
            for email, row in db.execute(query)
        ]
    elif kind == "redemptions":
        head = ["created_at", "email", "reward", "points", "cost_cents", "status", "voucher_code", "note"]
        query = (
            select(User.email, RewardRedemption)
            .join(RewardRedemption, RewardRedemption.user_id == User.id)
            .where(User.organization_id == org)
            .order_by(RewardRedemption.created_at)
        )
        rows = [[iso(row.created_at), email, row.item_name, row.points, row.cost_cents, row.status, row.voucher_code, row.note] for email, row in db.execute(query)]
    else:
        raise RewardError(400, "Choose users, ledger or redemptions")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(head)
    for row in rows:
        writer.writerow([_cell(value) for value in row])
    return out.getvalue()


def _cell(value) -> object:
    """Stop a spreadsheet from running a name or note as a formula."""
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + value
    return value
