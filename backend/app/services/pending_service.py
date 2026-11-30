"""Charges and withdrawals that wait until the USDT wallet can pay them.

The wallet balance never goes below zero. A shortfall stays in this journal
and is taken, oldest first, after a deposit or a Project Coin conversion.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import CoinDayHold, OperatingCycle, PendingDeduction, User
from app.services.asset_service import AssetError, _available, _position, request_withdrawal


_tables_ready = False


def ensure_pending_tables(db: Session) -> None:
    global _tables_ready
    if _tables_ready:
        return
    bind = db.get_bind()
    PendingDeduction.__table__.create(bind=bind, checkfirst=True)
    CoinDayHold.__table__.create(bind=bind, checkfirst=True)
    _tables_ready = True


def remember_operating_gap(db: Session, user: User, cycle: OperatingCycle) -> None:
    ensure_pending_tables(db)
    remaining = (cycle.target - cycle.collected).quantize(Decimal("0.01"))
    if remaining <= 0:
        return
    source = f"cycle:{cycle.id}"
    row = db.scalar(
        select(PendingDeduction).where(
            PendingDeduction.organization_id == user.organization_id,
            PendingDeduction.source_key == source,
        )
    )
    if row is None:
        db.add(
            PendingDeduction(
                organization_id=user.organization_id,
                user_id=user.id,
                currency="usdttrc20",
                amount=remaining,
                reason="Operating expense",
                kind="expense",
                status="pending",
                source_key=source,
            )
        )
    elif row.status == "pending":
        row.amount = remaining
    db.flush()


def pending_journal(db: Session, user: User) -> dict:
    ensure_pending_tables(db)
    net = _position(db, user, "usdttrc20")
    uncovered = (-net).quantize(Decimal("0.01")) if net < 0 else Decimal("0.00")
    lines = []
    if uncovered > 0:
        lines.append(
            {
                "reason": "Posted charges waiting for funds",
                "amount": format(uncovered, "f"),
                "status": "waiting",
                "earned_on": "",
                "kind": "shortfall",
            }
        )
    rows = db.scalars(
        select(PendingDeduction)
        .where(
            PendingDeduction.organization_id == user.organization_id,
            PendingDeduction.user_id == user.id,
            PendingDeduction.status == "pending",
        )
        .order_by(PendingDeduction.created_at)
    ).all()
    for row in rows:
        lines.append(
            {
                "reason": row.reason,
                "amount": format(row.amount, "f"),
                "status": "pending",
                "earned_on": row.earned_on.isoformat() if row.earned_on else "",
                "kind": row.kind,
            }
        )
    return {"lines": lines}


def apply_pending(db: Session, user: User | None) -> None:
    if user is None:
        return
    ensure_pending_tables(db)
    rows = db.scalars(
        select(PendingDeduction)
        .where(
            PendingDeduction.organization_id == user.organization_id,
            PendingDeduction.user_id == user.id,
            PendingDeduction.status == "pending",
        )
        .order_by(PendingDeduction.created_at)
    ).all()
    for row in rows:
        if _available(db, user, row.currency or "usdttrc20") <= 0:
            return
        if row.kind == "withdraw":
            _apply_withdrawal(db, user, row)
        else:
            _apply_expense(db, user, row)


def _apply_expense(db: Session, user: User, row: PendingDeduction) -> None:
    from app.services.expense_service import apply_operating_amount

    if not str(row.source_key).startswith("cycle:"):
        return
    cycle_id = str(row.source_key).split(":", 1)[1]
    try:
        cycle = db.get(OperatingCycle, UUID(cycle_id))
    except ValueError:
        return
    if cycle is None or cycle.status != "active":
        row.status = "applied"
        row.applied_at = datetime.now(timezone.utc)
        return
    taken = apply_operating_amount(db, user, cycle, row.amount)
    if taken <= 0:
        return
    left = (row.amount - taken).quantize(Decimal("0.01"))
    row.amount = left
    if left <= 0:
        row.status = "applied"
        row.applied_at = datetime.now(timezone.utc)


def _apply_withdrawal(db: Session, user: User, row: PendingDeduction) -> None:
    if _available(db, user, row.currency or "usdttrc20") < row.amount:
        return
    try:
        body = request_withdrawal(db, user, row.currency or "usdttrc20", row.amount, row.address, "")
    except AssetError:
        return
    row.status = "applied"
    row.applied_at = datetime.now(timezone.utc)
    hold = db.scalar(select(CoinDayHold).where(CoinDayHold.pending_id == row.id, CoinDayHold.status == "reserved"))
    if hold is not None and body.get("id"):
        hold.transfer_id = UUID(str(body["id"]))
        _stamp_day(db, hold.transfer_id, hold.earned_on)


def queue_withdrawal(db: Session, user: User, amount: Decimal, address: str, earned_on: date | None, hold: CoinDayHold | None) -> dict:
    ensure_pending_tables(db)
    row = PendingDeduction(
        organization_id=user.organization_id,
        user_id=user.id,
        currency="usdttrc20",
        amount=amount,
        reason=f"Withdrawal for {earned_on.isoformat()}" if earned_on else "Withdrawal",
        earned_on=earned_on,
        kind="withdraw",
        status="pending",
        source_key=f"withdraw:{uuid4().hex}",
        address=address,
    )
    db.add(row)
    db.flush()
    if hold is not None:
        hold.pending_id = row.id
    return {
        "id": str(row.id),
        "status": "pending",
        "amount": format(amount, "f"),
        "currency": "usdttrc20",
        "direction": "withdraw",
        "address": address,
        "note": "Waiting until this wallet is funded",
        "purpose_label": "Withdrawal",
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


def _stamp_day(db: Session, transfer_id, earned_on: date) -> None:
    from app.models.entities import AssetTransfer

    transfer = db.get(AssetTransfer, transfer_id)
    if transfer is not None and not transfer.note:
        transfer.note = f"Day {earned_on.isoformat()}"
