from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.entities import User
from app.models.reward_entities import RewardAccount, RewardTransaction
from app.services.rewards.common import RewardError, account_for, utcnow


def post(
    db: Session,
    user: User,
    *,
    kind: str,
    points: int,
    source_key: str,
    description: str,
    evidence_key: str = "",
    source_type: str = "",
    source_ref: str = "",
    reason: str = "",
    campaign_id=None,
    reverses_id=None,
    actor_user_id=None,
    occurred_at: datetime | None = None,
) -> RewardTransaction | None:
    """Write one ledger row and move the balance with it. Returns None if this event was already recorded."""
    if isinstance(points, bool) or not isinstance(points, int) or points == 0:
        raise RewardError(400, "Points must be a whole number other than zero")
    account = account_for(db, user, lock=True)
    created = db.scalar(
        insert(RewardTransaction)
        .values(
            organization_id=user.organization_id,
            user_id=user.id,
            account_id=account.id,
            kind=kind,
            points=points,
            balance_after=account.balance + points,
            source_key=source_key[:160],
            evidence_key=evidence_key[:160],
            source_type=source_type,
            source_ref=source_ref[:160],
            description=description[:240],
            reason=reason[:500],
            campaign_id=campaign_id,
            reverses_id=reverses_id,
            actor_user_id=actor_user_id,
            occurred_at=occurred_at or utcnow(),
        )
        .on_conflict_do_nothing()
        .returning(RewardTransaction.id)
    )
    if created is None:
        return None
    account.balance += points
    if kind in {"earn", "adjust"}:
        account.lifetime_earned += points
    elif kind == "redeem":
        account.lifetime_redeemed -= points
    elif kind == "refund":
        account.lifetime_redeemed -= points
    elif kind == "reversal":
        account.lifetime_earned += points
    db.flush()
    return db.get(RewardTransaction, created)


def reverse(db: Session, actor: User, transaction_id, reason: str) -> RewardTransaction:
    original = db.get(RewardTransaction, transaction_id)
    if original is None or original.organization_id != actor.organization_id:
        raise RewardError(404, "That reward transaction was not found")
    if original.kind not in {"earn", "adjust"}:
        raise RewardError(400, "Only earned or adjusted points can be reversed. Cancel the redemption instead.")
    row = post(
        db,
        db.get(User, original.user_id),
        kind="reversal",
        points=-original.points,
        source_key=f"reversal:{original.id}",
        description=f"Reversed: {original.description}",
        source_type="reward_transaction",
        source_ref=str(original.id),
        reason=reason,
        campaign_id=original.campaign_id,
        reverses_id=original.id,
        actor_user_id=actor.id,
    )
    if row is None:
        raise RewardError(409, "That transaction was already reversed")
    return row


def completed_activities(db: Session, user_id) -> int:
    reversed_ids = select(RewardTransaction.reverses_id).where(RewardTransaction.user_id == user_id, RewardTransaction.reverses_id.is_not(None))
    return int(
        db.scalar(
            select(func.count())
            .select_from(RewardTransaction)
            .where(RewardTransaction.user_id == user_id, RewardTransaction.kind == "earn", RewardTransaction.id.not_in(reversed_ids))
        )
        or 0
    )


def drift(db: Session, organization_id) -> list[dict]:
    """Accounts whose stored totals do not equal the sum of their ledger."""
    totals = {
        row.account_id: row
        for row in db.execute(
            select(
                RewardTransaction.account_id,
                func.sum(RewardTransaction.points).label("balance"),
                func.coalesce(func.sum(RewardTransaction.points).filter(RewardTransaction.kind.in_(("earn", "adjust", "reversal"))), 0).label("earned"),
                func.coalesce(-func.sum(RewardTransaction.points).filter(RewardTransaction.kind.in_(("redeem", "refund"))), 0).label("redeemed"),
            )
            .where(RewardTransaction.organization_id == organization_id)
            .group_by(RewardTransaction.account_id)
        )
    }
    found = []
    for account in db.scalars(select(RewardAccount).where(RewardAccount.organization_id == organization_id)):
        total = totals.get(account.id)
        ledger = (int(total.balance), int(total.earned), int(total.redeemed)) if total else (0, 0, 0)
        stored = (account.balance, account.lifetime_earned, account.lifetime_redeemed)
        if ledger != stored:
            found.append({"user_id": str(account.user_id), "stored": list(stored), "ledger": list(ledger)})
    return found
