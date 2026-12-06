"""Per-user WhatsApp phone + category preferences for account updates."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.entities import User, UserWhatsAppPrefs
from app.services.whatsapp_service import WhatsAppError, _normalize_phone, send_whatsapp

logger = logging.getLogger(__name__)

CATEGORIES = (
    "logins",
    "deposits",
    "withdrawals",
    "fees",
    "contracts",
    "mining",
    "conversions",
    "support",
)

_PREF_COLUMNS = {
    "logins": "pref_logins",
    "deposits": "pref_deposits",
    "withdrawals": "pref_withdrawals",
    "fees": "pref_fees",
    "contracts": "pref_contracts",
    "mining": "pref_mining",
    "conversions": "pref_conversions",
    "support": "pref_support",
}


def ensure_prefs_table(db: Session) -> None:
    UserWhatsAppPrefs.__table__.create(bind=db.get_bind(), checkfirst=True)


def prefs_view(db: Session, user: User) -> dict:
    ensure_prefs_table(db)
    row = db.get(UserWhatsAppPrefs, user.id)
    if row is None:
        return {
            "phone": "",
            "enabled": False,
            "categories": {name: name != "logins" for name in CATEGORIES},
            "docs": "https://reawap.com/docs",
        }
    return {
        "phone": row.phone,
        "enabled": bool(row.enabled and row.phone),
        "categories": {name: bool(getattr(row, col)) for name, col in _PREF_COLUMNS.items()},
        "docs": "https://reawap.com/docs",
    }


def save_prefs(
    db: Session,
    user: User,
    *,
    phone: str,
    enabled: bool = True,
    categories: dict | None = None,
) -> dict:
    ensure_prefs_table(db)
    normalized = _normalize_phone(phone) if phone.strip() else ""
    if enabled and not normalized:
        # Allow clearing with enabled=false and blank phone
        if phone.strip():
            raise WhatsAppError(400, "Use an international phone number like +256767532251")
        raise WhatsAppError(400, "Enter your WhatsApp phone number")
    row = db.get(UserWhatsAppPrefs, user.id)
    if row is None:
        row = UserWhatsAppPrefs(user_id=user.id, organization_id=user.organization_id)
        db.add(row)
    row.organization_id = user.organization_id
    if phone.strip() or not row.phone:
        row.phone = normalized
    row.enabled = bool(enabled and row.phone)
    incoming = categories if isinstance(categories, dict) else {}
    for name, col in _PREF_COLUMNS.items():
        if name in incoming:
            setattr(row, col, bool(incoming[name]))
    db.flush()
    return prefs_view(db, user)


def send_test(db: Session, user: User) -> dict:
    text = "Maestro WhatsApp updates are connected. You will get the categories you enabled."
    if not notify_user(db, user.id, text, category="support"):
        raise WhatsAppError(400, "Save your WhatsApp number and turn updates on first")
    return {"sent": True}


def category_allowed(row: UserWhatsAppPrefs | None, category: str) -> bool:
    if row is None or not row.enabled or not row.phone:
        return False
    col = _PREF_COLUMNS.get(category)
    if not col:
        return False
    return bool(getattr(row, col, False))


def notify_user(db: Session, user_id: UUID, text: str, *, category: str) -> bool:
    try:
        ensure_prefs_table(db)
        row = db.get(UserWhatsAppPrefs, user_id)
        if not category_allowed(row, category):
            return False
        send_whatsapp(db, row.organization_id, to=row.phone, text=text[:4096])
        return True
    except Exception:
        logger.warning("whatsapp_notice_failed category=%s", category, exc_info=True)
        return False


def notify_account(db: Session, user_id: UUID, text: str, *, category: str) -> None:
    """Fan out to Telegram (all categories) and WhatsApp (when opted in)."""
    try:
        from app.services.telegram_notice_service import notify_user as telegram_notify

        telegram_notify(db, user_id, text)
    except Exception:
        logger.warning("telegram_fanout_failed", exc_info=True)
    notify_user(db, user_id, text, category=category)
