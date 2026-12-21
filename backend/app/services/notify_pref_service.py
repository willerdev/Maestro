"""Per-login WhatsApp number and alert switches."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.entities import AccountGrant, User, UserNotifyPref
from app.services.whatsapp_service import WhatsAppError, normalize_phone, send_whatsapp

logger = logging.getLogger(__name__)


class NotifyPrefError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_table(db: Session) -> None:
    UserNotifyPref.__table__.create(bind=db.get_bind(), checkfirst=True)


def pref_view(db: Session, user: User) -> dict:
    ensure_table(db)
    row = db.get(UserNotifyPref, user.id)
    phone = "" if row is None else str(row.phone or "")
    whatsapp_alerts = bool(row.whatsapp_alerts) if row is not None else False
    trade_alerts = bool(row.trade_alerts) if row is not None else False
    return {
        "phone": phone,
        "whatsapp_alerts": whatsapp_alerts,
        "trade_alerts": trade_alerts,
        "whatsapp_ready": bool(phone and whatsapp_alerts),
    }


def save_prefs(
    db: Session,
    user: User,
    *,
    phone: str | None = None,
    whatsapp_alerts: bool | None = None,
    trade_alerts: bool | None = None,
) -> dict:
    ensure_table(db)
    row = db.get(UserNotifyPref, user.id)
    if row is None:
        row = UserNotifyPref(
            user_id=user.id,
            organization_id=user.organization_id,
            phone="",
            whatsapp_alerts=False,
            trade_alerts=False,
        )
        db.add(row)
        db.flush()
    if phone is not None:
        cleaned = str(phone or "").strip()
        if not cleaned:
            row.phone = ""
            row.whatsapp_alerts = False
            row.trade_alerts = False
        else:
            normalized = normalize_phone(cleaned)
            if not normalized:
                raise NotifyPrefError(400, "Use an international phone number like +254712345678")
            row.phone = normalized
            if whatsapp_alerts is None and not row.whatsapp_alerts:
                row.whatsapp_alerts = True
    if whatsapp_alerts is not None:
        row.whatsapp_alerts = bool(whatsapp_alerts) and bool(row.phone)
    if trade_alerts is not None:
        if trade_alerts and not row.phone:
            raise NotifyPrefError(400, "Save a WhatsApp number before turning on trade alerts")
        row.trade_alerts = bool(trade_alerts) and bool(row.phone)
    row.organization_id = user.organization_id
    db.flush()
    return pref_view(db, user)


def deposit_credited_message(amount: str, currency: str) -> str:
    coin = (currency or "USDT").upper()
    if coin in {"USDTTRC20", "USDT"}:
        coin = "USDT"
    return f"Your deposit of {amount} {coin} is in your wallet and available to use."


def notify_deposit_credited(db: Session, user_id, amount: str, currency: str, *, transfer_id: str = "") -> bool:
    text = deposit_credited_message(amount, currency)
    key = f"user-deposit-{transfer_id}" if transfer_id else ""
    return notify_user_whatsapp(db, user_id, text, trade=False, idempotency_key=key)


def notify_trade_alert(db: Session, user_id, text: str, *, idempotency_key: str = "") -> bool:
    return notify_user_whatsapp(db, user_id, text, trade=True, idempotency_key=idempotency_key)


def notify_account_trade_alerts(db: Session, account_id, text: str, *, idempotency_key: str = "") -> int:
    from sqlalchemy import select

    grants = db.scalars(select(AccountGrant.user_id).where(AccountGrant.account_id == account_id)).all()
    sent = 0
    for user_id in grants:
        key = f"{idempotency_key}-{user_id}" if idempotency_key else ""
        if notify_trade_alert(db, user_id, text, idempotency_key=key):
            sent += 1
    return sent


def notify_user_whatsapp(
    db: Session,
    user_id,
    text: str,
    *,
    trade: bool = False,
    idempotency_key: str = "",
) -> bool:
    try:
        ensure_table(db)
        user = db.get(User, user_id if isinstance(user_id, UUID) else UUID(str(user_id)))
        if user is None:
            return False
        row = db.get(UserNotifyPref, user.id)
        if row is None or not row.phone or not row.whatsapp_alerts:
            return False
        if trade and not row.trade_alerts:
            return False
        send_whatsapp(
            db,
            user.organization_id,
            to=row.phone,
            text=(text or "")[:4096],
            idempotency_key=idempotency_key,
        )
        return True
    except WhatsAppError:
        logger.warning("user_whatsapp_rejected")
        return False
    except Exception:
        logger.warning("user_whatsapp_failed", exc_info=True)
        return False
