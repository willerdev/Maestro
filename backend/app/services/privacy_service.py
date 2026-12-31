"""Self-service privacy controls: investor opt-out, data export, and data deletion.

Financial rows (ledger, transfers, investor results) are retained for accounting
and audit obligations. Deletion removes personal data and blocks sign-in; it never
rewrites the financial history of the platform.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import new_token, verify_password
from app.domain.audit import write_audit
from app.models.entities import (
    Account,
    AssetTransfer,
    InvestorDayResult,
    InvestorDesk,
    InvestorWithdrawal,
    MfaFactor,
    Notification,
    PasswordResetToken,
    Session as AuthSession,
    User,
    UserNotifyPref,
    UserPayoutAddress,
    UserTelegramNotice,
)


class PrivacyError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail


def _iso(value) -> str | None:
    return None if value is None else value.isoformat()


def _num(value) -> str:
    return format(Decimal(value or 0), "f")


def _desk(db: Session, user: User) -> InvestorDesk | None:
    return db.scalar(select(InvestorDesk).where(InvestorDesk.user_id == user.id))


def privacy_status(db: Session, user: User) -> dict:
    desk = _desk(db, user)
    return {
        "email": user.email,
        "investor_status": "not_enrolled" if desk is None else desk.status,
        "investor_opted_out": bool(desk is not None and desk.status == "opted_out"),
    }


def opt_out_investment(db: Session, user: User) -> dict:
    """Stop daily Investor earnings. Balance and history stay withdrawable."""
    desk = _desk(db, user)
    if desk is None or desk.consented_at is None:
        raise PrivacyError(404, "You are not enrolled in the Investor program")
    if desk.status != "opted_out":
        before = {"status": desk.status}
        desk.status = "opted_out"
        desk.updated_at = datetime.now(timezone.utc)
        write_audit(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="investor_opt_out",
            entity_type="investor_desk",
            entity_id=str(desk.id),
            before=before,
            after={"status": "opted_out"},
        )
    from app.services.investor_desk_service import _settled_balance

    return {
        "status": "opted_out",
        "balance": _num(_settled_balance(db, desk)),
        "message": "Daily Investor earnings are stopped. Your balance and history stay available for withdrawal.",
    }


def export_user_data(db: Session, user: User) -> dict:
    """Everything personal we can return as one portable JSON document."""
    from app.services.auth_service import role_codes_for

    desk = _desk(db, user)
    results = []
    withdrawals = []
    if desk is not None:
        rows = db.scalars(
            select(InvestorDayResult).where(InvestorDayResult.desk_id == desk.id).order_by(InvestorDayResult.as_of)
        ).all()
        results = [
            {"date": row.as_of.isoformat(), "amount": _num(row.realized_pnl), "status": row.status, "source": row.source}
            for row in rows
        ]
        wrows = db.scalars(
            select(InvestorWithdrawal).where(InvestorWithdrawal.desk_id == desk.id).order_by(InvestorWithdrawal.created_at)
        ).all()
        withdrawals = [
            {
                "requested_at": _iso(row.created_at),
                "gross": _num(row.gross),
                "fee": _num(row.fee),
                "net": _num(row.net),
                "status": row.status,
                "settled_at": _iso(row.settled_at),
            }
            for row in wrows
        ]

    transfers = db.scalars(
        select(AssetTransfer).where(AssetTransfer.user_id == user.id).order_by(AssetTransfer.created_at.desc()).limit(1000)
    ).all()
    accounts = db.scalars(select(Account).where(Account.organization_id == user.organization_id)).all()
    notifications = db.scalars(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(200)
    ).all()

    chain_wallet = None
    try:
        from app.models.chain_entities import ChainWallet

        wallet = db.scalar(select(ChainWallet).where(ChainWallet.user_id == user.id))
        if wallet is not None:
            chain_wallet = {"address": wallet.address, "public_key": wallet.public_key}
    except Exception:
        chain_wallet = None

    return {
        "format": "maestro-data-export",
        "version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "profile": {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "roles": role_codes_for(db, user),
            "created_at": _iso(user.created_at),
        },
        "investor": None
        if desk is None
        else {
            "status": desk.status,
            "market_mode": desk.market_mode,
            "consented_at": _iso(desk.consented_at),
            "funded_amount": _num(desk.funded_amount),
            "funded_at": _iso(desk.funded_at),
            "daily_results": results,
            "withdrawals": withdrawals,
        },
        "wallet_transfers": [
            {
                "created_at": _iso(row.created_at),
                "currency": row.currency,
                "direction": row.direction,
                "amount": _num(row.amount),
                "status": row.status,
                "note": row.note,
                "reference": row.order_id,
            }
            for row in transfers
        ],
        "accounts": [
            {
                "display_name": row.display_name,
                "broker": row.broker,
                "connection_method": row.connection_method,
                "currency": row.currency,
                "status": row.status,
                "created_at": _iso(row.created_at),
            }
            for row in accounts
        ],
        "notifications": [
            {"created_at": _iso(row.created_at), "title": row.title, "body": row.body, "channel": row.channel}
            for row in notifications
        ],
        "chain_wallet": chain_wallet,
        "retention_note": "Financial and audit records are retained for accounting obligations even after account deletion.",
    }


def delete_user_data(db: Session, user: User, password: str, confirm: str) -> dict:
    """Erase personal data and block sign-in, keeping financial books intact."""
    if confirm != "DELETE":
        raise PrivacyError(400, "Type DELETE to confirm")
    if not password or not verify_password(password, user.password_hash):
        raise PrivacyError(403, "Password is incorrect")

    now = datetime.now(timezone.utc)
    masked_email = (user.email[:2] + "***") if user.email else "***"

    desk = _desk(db, user)
    if desk is not None and desk.status != "opted_out":
        desk.status = "opted_out"
        desk.updated_at = now

    for session in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))):
        session.revoked_at = now
    for model in (MfaFactor, PasswordResetToken, UserTelegramNotice, UserNotifyPref, UserPayoutAddress):
        for row in db.scalars(select(model).where(model.user_id == user.id)):
            db.delete(row)

    user.email = f"deleted-{user.id.hex[:16]}@deleted.maestro"
    user.full_name = "Deleted User"
    user.password_hash = f"!deleted-{new_token(16)}"
    user.is_active = False
    user.mfa_required = False
    user.flash_yield_view = False
    user.flash_yield_trade = False
    user.updated_at = now

    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="user_data_deleted",
        entity_type="user",
        entity_id=str(user.id),
        before={"email": masked_email},
        after={"email": user.email, "is_active": False, "investor_status": "opted_out"},
    )
    return {
        "deleted": True,
        "message": "Your personal data is erased and sign-in is disabled. Financial and audit records are retained as required.",
    }
