"""WhatsApp messaging via Reawap (https://reawap.com/docs)."""

from __future__ import annotations

import logging
import re
from uuid import UUID, uuid4

import httpx
from cryptography.exceptions import InvalidTag
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.encryption import EncryptionError, decrypt_json, encrypt_json
from app.core.resilience import CircuitBreaker, CircuitOpen
from app.domain.audit import write_audit
from app.models.entities import SystemConfig, User

logger = logging.getLogger(__name__)

REAWAP_BASE = "https://reawap.com/api/v1"
_KEY = re.compile(r"^rw_live_[A-Za-z0-9_-]{8,}$")
_whatsapp_breaker = CircuitBreaker(fail_max=4, reset_seconds=60)


class WhatsAppError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def whatsapp_status(db: Session, organization_id: UUID) -> dict:
    secret = _whatsapp_secret(db, organization_id)
    key = _api_key(secret)
    return {
        "provider": "reawap",
        "configured": bool(key),
        "api_key_set": bool(key),
        "default_to": str(secret.get("default_to") or ""),
        "docs": "https://reawap.com/docs",
    }


def save_whatsapp_settings(
    db: Session,
    actor: User,
    *,
    api_key: str,
    default_to: str = "",
    ip: str = "",
) -> dict:
    secret = _whatsapp_secret(db, actor.organization_id)
    key = api_key.strip()
    if key:
        if not _KEY.match(key):
            raise WhatsAppError(400, "A Reawap API key starts with rw_live_")
        secret["api_key"] = key
    elif not secret.get("api_key") and not get_settings().reawap_api_key.strip():
        raise WhatsAppError(400, "Paste the Reawap API key from https://reawap.com")
    if default_to.strip():
        phone = _normalize_phone(default_to)
        if not phone:
            raise WhatsAppError(400, "Use an international phone number like +254712345678")
        secret["default_to"] = phone
    _write_whatsapp_secret(db, actor.organization_id, secret)
    write_audit(
        db,
        organization_id=actor.organization_id,
        actor_user_id=actor.id,
        action="whatsapp_settings_saved",
        entity_type="whatsapp",
        entity_id=str(actor.organization_id),
        after={"api_key_set": True, "default_to": bool(secret.get("default_to"))},
        ip_address=ip,
    )
    return whatsapp_status(db, actor.organization_id)


def send_whatsapp(
    db: Session,
    organization_id: UUID,
    *,
    to: str,
    text: str,
    idempotency_key: str = "",
) -> dict:
    key = api_key_for(db, organization_id)
    if not key:
        raise WhatsAppError(400, "Save a Reawap API key in Settings first")
    phone = _normalize_phone(to)
    body = (text or "").strip()
    if not phone:
        raise WhatsAppError(400, "Use an international phone number like +254712345678")
    if not body:
        raise WhatsAppError(400, "Message text is required")
    if len(body) > 4096:
        raise WhatsAppError(400, "Message text must be 4096 characters or fewer")
    return _post_message(key, phone, body, idempotency_key=idempotency_key)


def probe_number(db: Session, organization_id: UUID) -> dict:
    key = api_key_for(db, organization_id)
    if not key:
        return {"ok": False, "detail": "API key not configured"}
    try:
        with httpx.Client(timeout=12) as client:
            response = client.get(f"{REAWAP_BASE}/number", headers=_headers(key))
    except httpx.HTTPError as exc:
        return {"ok": False, "detail": f"Reawap unreachable: {exc.__class__.__name__}"}
    if response.status_code >= 300:
        return {"ok": False, "detail": _public_error(response)}
    data = response.json() if response.content else {}
    if not isinstance(data, dict):
        data = {}
    return {
        "ok": True,
        "status": str(data.get("status") or data.get("state") or ""),
        "phone": str(data.get("phone") or ""),
        "name": str(data.get("name") or ""),
    }


def api_key_for(db: Session, organization_id: UUID) -> str:
    return _api_key(_whatsapp_secret(db, organization_id))


def send_channel_message(db: Session, organization_id: UUID, to: str, text: str) -> tuple[str, str]:
    """Alert-channel helper: returns (status, error_code)."""
    try:
        send_whatsapp(db, organization_id, to=to, text=text)
        return "sent", ""
    except WhatsAppError as exc:
        if "key" in exc.detail.lower() or "Save a Reawap" in exc.detail:
            return "not_configured", "whatsapp_not_configured"
        return "failed", exc.detail[:80]
    except CircuitOpen:
        return "circuit_open", "whatsapp_circuit_open"
    except Exception:
        logger.exception("whatsapp_send_failed")
        return "failed", "whatsapp_error"


def admin_phone(db: Session, organization_id: UUID) -> str:
    settings = get_settings()
    secret = _whatsapp_secret(db, organization_id)
    return (
        _normalize_phone(str(secret.get("default_to") or ""))
        or _normalize_phone(settings.flash_yield_admin_phone)
        or "+256767532251"
    )


def flash_yield_phones(db: Session, organization_id: UUID) -> list[str]:
    """Admin / default number plus Flash Yield–only extra recipients."""
    settings = get_settings()
    secret = _whatsapp_secret(db, organization_id)
    phones: list[str] = []
    primary = admin_phone(db, organization_id)
    if primary:
        phones.append(primary)
    extras = [
        str(secret.get("flash_yield_extra_to") or ""),
        settings.flash_yield_whatsapp_phones,
    ]
    for blob in extras:
        for part in str(blob or "").split(","):
            phone = _normalize_phone(part)
            if phone and phone not in phones:
                phones.append(phone)
    return phones


def notify_admin_whatsapp(
    db: Session,
    organization_id: UUID,
    text: str,
    *,
    idempotency_key: str = "",
) -> bool:
    """Best-effort WhatsApp to the org admin / default_to number, and the same text as a phone push."""
    body = (text or "")[:4096]
    _push_whatsapp_copy(db, organization_id, body, [admin_phone(db, organization_id)])
    try:
        send_whatsapp(
            db,
            organization_id,
            to=admin_phone(db, organization_id),
            text=body,
            idempotency_key=idempotency_key,
        )
        return True
    except Exception:
        logger.exception("whatsapp_admin_notify_failed")
        return False


def _push_whatsapp_copy(db: Session, organization_id: UUID, text: str, phones: list[str]) -> None:
    """Send the WhatsApp text to Maestro phones for the same admins and matching numbers."""
    body = (text or "").strip()
    if not body:
        return
    try:
        from app.models.entities import Role, UserNotifyPref, UserRole
        from app.services.fcm_service import push_user_notice

        title = body.splitlines()[0].strip()[:200] or "Maestro"
        wanted = {_normalize_phone(phone) for phone in phones if _normalize_phone(phone)}
        user_ids = set(
            db.scalars(
                select(User.id)
                .join(UserRole, UserRole.user_id == User.id)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    User.organization_id == organization_id,
                    User.is_active.is_(True),
                    Role.code.in_(("SUPER_ADMIN", "ADMIN")),
                )
            ).all()
        )
        if wanted:
            UserNotifyPref.__table__.create(bind=db.get_bind(), checkfirst=True)
            prefs = db.scalars(select(UserNotifyPref).where(UserNotifyPref.organization_id == organization_id)).all()
            for pref in prefs:
                if _normalize_phone(pref.phone) in wanted:
                    user_ids.add(pref.user_id)
        for user_id in user_ids:
            push_user_notice(db, user_id, title, body[:1000], item_key=f"whatsapp:{title}:{body[:80]}")
    except Exception:
        logger.exception("whatsapp_push_copy_failed")


def _idempotency_key(raw: str) -> str:
    """Reawap allows only letters, numbers, dots, dashes, underscores (max 100)."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "-", str(raw or ""))
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-._")
    return cleaned[:100]


def notify_flash_yield_whatsapp(
    db: Session,
    organization_id: UUID,
    text: str,
    *,
    idempotency_key: str = "",
) -> bool:
    """Best-effort WhatsApp to all Flash Yield recipients (admin + FY extras), and the same text as a phone push."""
    body = (text or "")[:4096]
    phones = flash_yield_phones(db, organization_id)
    _push_whatsapp_copy(db, organization_id, body, phones)
    any_ok = False
    for phone in phones:
        try:
            key = ""
            if idempotency_key:
                key = _idempotency_key(f"{idempotency_key}-{phone}")
            send_whatsapp(
                db,
                organization_id,
                to=phone,
                text=body,
                idempotency_key=key,
            )
            any_ok = True
        except Exception:
            logger.exception("whatsapp_flash_yield_notify_failed to=%s", phone)
    return any_ok


def format_money_tx_message(
    *,
    title: str,
    email: str,
    amount: str,
    currency: str = "USDT",
    status: str = "",
    tx_id: str = "",
    tx_hash: str = "",
    address: str = "",
    note: str = "",
    tronscan_url: str = "",
) -> str:
    lines = [title, f"User: {email or '—'}", f"Amount: {amount} {currency}"]
    if status:
        lines.append(f"Status: {status}")
    if tx_id:
        lines.append(f"Tx id: {tx_id}")
    if tx_hash:
        lines.append(f"Tx hash: {tx_hash}")
    if address:
        lines.append(f"Address: {address}")
    if tronscan_url:
        lines.append(f"Tronscan: {tronscan_url}")
    if note:
        lines.append(f"Note: {note}")
    return "\n".join(lines)


def _post_message(api_key: str, to: str, text: str, *, idempotency_key: str = "") -> dict:
    headers = _headers(api_key)
    key = _idempotency_key(idempotency_key) if idempotency_key else ""
    if key:
        headers["Idempotency-Key"] = key
    payload = {"to": to, "text": text}

    def call() -> httpx.Response:
        with httpx.Client(timeout=20) as client:
            return client.post(f"{REAWAP_BASE}/messages", headers=headers, json=payload)

    try:
        response = _whatsapp_breaker.call(call)
    except CircuitOpen:
        raise WhatsAppError(503, "WhatsApp sending is temporarily paused after repeated failures") from None
    except httpx.HTTPError as exc:
        raise WhatsAppError(502, f"Reawap request failed: {exc.__class__.__name__}") from exc
    if response.status_code >= 300:
        code = response.status_code if 400 <= response.status_code < 500 else 502
        raise WhatsAppError(code, _public_error(response))
    data = response.json() if response.content else {}
    return data if isinstance(data, dict) else {"status": "queued"}


def _headers(api_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "Maestro",
        "Accept": "application/json",
    }


def _api_key(secret: dict) -> str:
    settings = get_settings()
    return str(secret.get("api_key") or settings.reawap_api_key or "").strip()


def normalize_phone(raw: str) -> str:
    return _normalize_phone(raw)


def _normalize_phone(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    digits = re.sub(r"[^\d+]", "", text)
    if digits.startswith("00"):
        digits = f"+{digits[2:]}"
    if digits.startswith("+"):
        body = re.sub(r"\D", "", digits[1:])
        return f"+{body}" if len(body) >= 8 else ""
    body = re.sub(r"\D", "", digits)
    return f"+{body}" if len(body) >= 8 else ""


def _public_error(response: httpx.Response) -> str:
    try:
        data = response.json()
    except Exception:
        data = {}
    if isinstance(data, dict):
        for key in ("detail", "message", "error", "code"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:200]
            if isinstance(value, dict):
                nested = value.get("message") or value.get("code")
                if isinstance(nested, str) and nested.strip():
                    return nested.strip()[:200]
    return f"Reawap HTTP {response.status_code}"


def _root_secret(db: Session, organization_id: UUID) -> dict:
    row = db.scalar(select(SystemConfig).where(SystemConfig.organization_id == organization_id))
    if row is None or not row.secret_ciphertext:
        return {}
    try:
        data = decrypt_json(row.secret_nonce, row.secret_ciphertext)
    except (InvalidTag, EncryptionError):
        return {}
    return data if isinstance(data, dict) else {}


def _whatsapp_secret(db: Session, organization_id: UUID) -> dict:
    nested = _root_secret(db, organization_id).get("whatsapp")
    return dict(nested) if isinstance(nested, dict) else {}


def _write_whatsapp_secret(db: Session, organization_id: UUID, whatsapp: dict) -> None:
    row = db.scalar(select(SystemConfig).where(SystemConfig.organization_id == organization_id))
    if row is None:
        row = SystemConfig(id=uuid4(), organization_id=organization_id)
        db.add(row)
        db.flush()
    root = _root_secret(db, organization_id)
    root["whatsapp"] = whatsapp
    nonce, ciphertext = encrypt_json(root)
    row.secret_nonce = nonce
    row.secret_ciphertext = ciphertext
    db.flush()
