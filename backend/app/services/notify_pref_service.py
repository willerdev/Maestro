"""Per-login notification channels: WhatsApp and email."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.models.entities import AccountGrant, User, UserNotifyPref
from app.services.email_service import email_credentials
from app.services.mailer import Mailer
from app.services.user_notice_log import record_user_notice
from app.services.whatsapp_service import WhatsAppError, normalize_phone, send_whatsapp

logger = logging.getLogger(__name__)


class NotifyPrefError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_table(db: Session) -> None:
    bind = db.get_bind()
    UserNotifyPref.__table__.create(bind=bind, checkfirst=True)
    try:
        columns = {column["name"] for column in inspect(bind).get_columns("user_notify_prefs")}
    except Exception:
        return
    if "email_alerts" not in columns:
        dialect = bind.dialect.name
        if dialect == "postgresql":
            db.execute(text("ALTER TABLE user_notify_prefs ADD COLUMN IF NOT EXISTS email_alerts BOOLEAN DEFAULT false"))
        else:
            db.execute(text("ALTER TABLE user_notify_prefs ADD COLUMN email_alerts BOOLEAN DEFAULT 0"))
        db.flush()


def pref_view(db: Session, user: User) -> dict:
    ensure_table(db)
    row = db.get(UserNotifyPref, user.id)
    phone = "" if row is None else str(row.phone or "")
    whatsapp_alerts = bool(row.whatsapp_alerts) if row is not None else False
    trade_alerts = bool(row.trade_alerts) if row is not None else False
    email_alerts = bool(getattr(row, "email_alerts", False)) if row is not None else False
    key, sender = email_credentials(db, user.organization_id)
    return {
        "phone": phone,
        "whatsapp_alerts": whatsapp_alerts,
        "trade_alerts": trade_alerts,
        "email_alerts": email_alerts,
        "whatsapp_ready": bool(phone and whatsapp_alerts),
        "email_ready": bool(email_alerts and user.email and key),
        "email": user.email or "",
        "email_from": sender or "",
        "email_configured": bool(key),
    }


def save_prefs(
    db: Session,
    user: User,
    *,
    phone: str | None = None,
    whatsapp_alerts: bool | None = None,
    trade_alerts: bool | None = None,
    email_alerts: bool | None = None,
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
            email_alerts=False,
        )
        db.add(row)
        db.flush()
    if phone is not None:
        cleaned = str(phone or "").strip()
        if not cleaned:
            row.phone = ""
            row.whatsapp_alerts = False
        else:
            normalized = normalize_phone(cleaned)
            if not normalized:
                raise NotifyPrefError(400, "Use an international phone number like +254712345678")
            row.phone = normalized
            if whatsapp_alerts is None and not row.whatsapp_alerts:
                row.whatsapp_alerts = True
    if whatsapp_alerts is not None:
        row.whatsapp_alerts = bool(whatsapp_alerts) and bool(row.phone)
    if email_alerts is not None:
        if email_alerts and not str(user.email or "").strip():
            raise NotifyPrefError(400, "Your login needs an email address first")
        row.email_alerts = bool(email_alerts)
    if trade_alerts is not None:
        if trade_alerts and not row.phone and not bool(getattr(row, "email_alerts", False)):
            raise NotifyPrefError(400, "Turn on email alerts or save a WhatsApp number before trade alerts")
        row.trade_alerts = bool(trade_alerts) and bool(row.phone or getattr(row, "email_alerts", False))
    row.organization_id = user.organization_id
    db.flush()
    return pref_view(db, user)


def deposit_credited_message(amount: str, currency: str) -> str:
    coin = (currency or "USDT").upper()
    if coin in {"USDTTRC20", "USDT"}:
        coin = "USDT"
    return f"Your deposit of {amount} {coin} is in your wallet and available to use."


def notify_deposit_credited(db: Session, user_id, amount: str, currency: str, *, transfer_id: str = "", push: bool = True) -> bool:
    text = deposit_credited_message(amount, currency)
    key = f"user-deposit-{transfer_id}" if transfer_id else ""
    return notify_user(db, user_id, "Deposit credited", text, trade=False, idempotency_key=key, push=push)


def notify_trade_alert(db: Session, user_id, text: str, *, idempotency_key: str = "") -> bool:
    return notify_user(db, user_id, "Trade alert", text, trade=True, idempotency_key=idempotency_key)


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
    return notify_user(db, user_id, "Maestro", text, trade=trade, idempotency_key=idempotency_key)


def notify_user(
    db: Session,
    user_id,
    subject: str,
    text: str,
    *,
    trade: bool = False,
    idempotency_key: str = "",
    push: bool = True,
    item_key: str = "",
) -> bool:
    try:
        ensure_table(db)
        user = db.get(User, user_id if isinstance(user_id, UUID) else UUID(str(user_id)))
        if user is None:
            return False
        row = db.get(UserNotifyPref, user.id)
        if trade and (row is None or not row.trade_alerts):
            return False
        body = (text or "")[:4096]
        sent = False
        title = subject or "Maestro"
        from app.services.fcm_service import push_user_notice

        notice_key = item_key or idempotency_key
        if push and push_user_notice(db, user.id, title, body, item_key=notice_key):
            sent = True
        if row is None:
            return sent
        if row.whatsapp_alerts and row.phone:
            try:
                send_whatsapp(
                    db,
                    user.organization_id,
                    to=row.phone,
                    text=body,
                    idempotency_key=idempotency_key,
                )
                sent = True
                record_user_notice(
                    db,
                    user.id,
                    channel="whatsapp",
                    title=title,
                    body=body,
                    status="sent",
                    provider="reawap",
                )
            except WhatsAppError as exc:
                logger.warning("user_whatsapp_rejected")
                record_user_notice(
                    db,
                    user.id,
                    channel="whatsapp",
                    title=title,
                    body=body,
                    status="failed",
                    provider="reawap",
                    error=str(exc.detail or "whatsapp_rejected"),
                )
            except Exception:
                logger.warning("user_whatsapp_failed", exc_info=True)
                record_user_notice(
                    db,
                    user.id,
                    channel="whatsapp",
                    title=title,
                    body=body,
                    status="failed",
                    provider="reawap",
                    error="whatsapp_failed",
                )
        if bool(getattr(row, "email_alerts", False)) and user.email:
            mailed = _send_user_email(db, user, subject=title, body=body)
            record_user_notice(
                db,
                user.id,
                channel="email",
                title=title,
                body=body,
                status="sent" if mailed else "failed",
                provider="email",
                error="" if mailed else "email_failed",
            )
            if mailed:
                sent = True
        return sent
    except Exception:
        logger.warning("user_notify_failed", exc_info=True)
        return False


def send_notify_test_email(db: Session, user: User) -> dict:
    ensure_table(db)
    key, sender = email_credentials(db, user.organization_id)
    if not key:
        raise NotifyPrefError(400, "Email delivery is not configured yet. Add RESEND_API_KEY on the server.")
    if not str(user.email or "").strip():
        raise NotifyPrefError(400, "Your login needs an email address first")
    mailer = Mailer()
    status = mailer.send(
        user.email,
        "Maestro notification test",
        "Email alerts are working. You will get deposit and trade notices here when email alerts are on.",
        api_key=key,
        sender=sender,
    )
    if status != "sent":
        record_user_notice(
            db,
            user.id,
            channel="email",
            title="Maestro notification test",
            body="Email alerts are working. You will get deposit and trade notices here when email alerts are on.",
            status="failed",
            provider=str(getattr(mailer, "provider", "") or "email"),
            error=mailer.last_error or status,
        )
        raise NotifyPrefError(502, mailer.last_error or "Resend did not accept the message")
    record_user_notice(
        db,
        user.id,
        channel="email",
        title="Maestro notification test",
        body="Email alerts are working. You will get deposit and trade notices here when email alerts are on.",
        status="sent",
        provider=str(getattr(mailer, "provider", "") or "email"),
    )
    return {"sent": True, "to": user.email, "from": sender}


def _send_user_email(db: Session, user: User, *, subject: str, body: str) -> bool:
    key, sender = email_credentials(db, user.organization_id)
    if not key or not user.email:
        return False
    mailer = Mailer()
    status = mailer.send(user.email, subject, body, api_key=key, sender=sender)
    if status != "sent":
        logger.warning("user_email_failed detail=%s", mailer.last_error or status)
        return False
    return True
