"""Admin WhatsApp digests: every 2 hours (summary) and every 24 hours (full)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.encryption import EncryptionError, decrypt_json, encrypt_json
from app.models.entities import AuditLog, Organization, SupportTicket, SystemConfig, User
from app.services.whatsapp_service import WhatsAppError, _normalize_phone, api_key_for, send_whatsapp

logger = logging.getLogger(__name__)

DEFAULT_ADMIN_PHONE = "+256767532251"
SUMMARY_HOURS = 2
FULL_HOURS = 24
TICK_SECONDS = 300

# Actions included in digests, grouped for the report.
ACTION_GROUPS = {
    "Logins": {"login", "login_mfa_required", "login_failed", "logout", "mfa_failed"},
    "Deposits": {"asset_deposit_requested", "asset_deposit_posted", "admin_wallet_allocated", "crypto_payment_updated"},
    "Withdrawals": {
        "asset_withdrawal_requested",
        "asset_withdrawal_approved",
        "asset_withdrawal_rejected",
        "asset_withdrawal_updated",
        "asset_withdrawal_resumed",
    },
    "Fees": {"operating_expense", "passprop_fee_charged", "passprop_fee_refunded"},
    "Contracts": {
        "contract_funded",
        "contract_withdrawn",
        "contract_cancelled",
        "contract_topup_backdated",
        "investment_daily_profit",
    },
    "Mining": {"mining_premium_accrual", "mining_upgrade_activated", "mining_upgrade_invoice"},
    "Conversions": {"pcoin_conversion_completed", "pcoin_credit_reviewed"},
    "Support": {"support_ticket_created", "support_ticket_replied"},
}


def digest_settings(db: Session, organization_id: UUID) -> dict:
    secret = _digest_secret(db, organization_id)
    phone = _normalize_phone(str(secret.get("admin_phone") or "")) or DEFAULT_ADMIN_PHONE
    return {
        "admin_phone": phone,
        "summary_hours": SUMMARY_HOURS,
        "full_hours": FULL_HOURS,
        "last_summary_at": str(secret.get("last_summary_at") or ""),
        "last_full_at": str(secret.get("last_full_at") or ""),
        "enabled": bool(secret.get("enabled", True)),
    }


def save_digest_settings(db: Session, organization_id: UUID, *, admin_phone: str = "", enabled: bool | None = None) -> dict:
    secret = _digest_secret(db, organization_id)
    if admin_phone.strip():
        phone = _normalize_phone(admin_phone)
        if not phone:
            raise WhatsAppError(400, "Use an international admin phone like +256767532251")
        secret["admin_phone"] = phone
    if enabled is not None:
        secret["enabled"] = bool(enabled)
    if "admin_phone" not in secret:
        secret["admin_phone"] = DEFAULT_ADMIN_PHONE
    _write_digest_secret(db, organization_id, secret)
    return digest_settings(db, organization_id)


def tick_digests(db: Session) -> dict:
    """Called periodically; sends due summary/full reports per organization with a Reawap key."""
    sent = {"summary": 0, "full": 0}
    orgs = list(db.scalars(select(Organization)).all())
    now = datetime.now(timezone.utc)
    for org in orgs:
        if not api_key_for(db, org.id):
            continue
        settings = digest_settings(db, org.id)
        if not settings.get("enabled"):
            continue
        secret = _digest_secret(db, org.id)
        phone = settings["admin_phone"]
        last_summary = _parse_ts(secret.get("last_summary_at"))
        last_full = _parse_ts(secret.get("last_full_at"))
        if last_summary is None or now - last_summary >= timedelta(hours=SUMMARY_HOURS):
            if _send_report(db, org.id, phone, kind="summary", since=now - timedelta(hours=SUMMARY_HOURS), now=now):
                secret["last_summary_at"] = now.isoformat()
                sent["summary"] += 1
        if last_full is None or now - last_full >= timedelta(hours=FULL_HOURS):
            if _send_report(db, org.id, phone, kind="full", since=now - timedelta(hours=FULL_HOURS), now=now):
                secret["last_full_at"] = now.isoformat()
                sent["full"] += 1
        _write_digest_secret(db, org.id, secret)
    return sent


def build_report(db: Session, organization_id: UUID, *, kind: str, since: datetime, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    rows = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.organization_id == organization_id, AuditLog.created_at >= since)
            .order_by(AuditLog.created_at.desc())
            .limit(800 if kind == "full" else 200)
        ).all()
    )
    open_tickets = db.scalars(
        select(SupportTicket).where(
            SupportTicket.organization_id == organization_id,
            SupportTicket.status == "open",
        )
    ).all()
    counts: dict[str, int] = {label: 0 for label in ACTION_GROUPS}
    other = 0
    detail_lines: list[str] = []
    for row in rows:
        matched = False
        for label, actions in ACTION_GROUPS.items():
            if row.action in actions:
                counts[label] += 1
                matched = True
                break
        if not matched:
            other += 1
            continue
        if kind == "full" or len(detail_lines) < 25:
            actor = _actor_email(db, row.actor_user_id)
            stamp = row.created_at.astimezone(timezone.utc).strftime("%H:%M") if row.created_at else ""
            detail_lines.append(f"• {stamp} {row.action}" + (f" · {actor}" if actor else ""))

    window = f"{SUMMARY_HOURS}h" if kind == "summary" else f"{FULL_HOURS}h"
    title = "Maestro summary" if kind == "summary" else "Maestro full activity report"
    lines = [
        f"*{title}* ({window})",
        f"Until {now.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC",
        "",
    ]
    for label, n in counts.items():
        if n:
            lines.append(f"{label}: {n}")
    if other:
        lines.append(f"Other audited actions: {other}")
    if not any(counts.values()) and not other:
        lines.append("No tracked activity in this window.")
    lines.append(f"Open support tickets: {len(open_tickets)}")
    if detail_lines:
        lines.append("")
        lines.append("Recent:" if kind == "summary" else "Details:")
        lines.extend(detail_lines[:40] if kind == "full" else detail_lines[:25])
    text = "\n".join(lines)
    return text[:4000]


def send_report_now(db: Session, organization_id: UUID, *, kind: str = "summary") -> dict:
    settings = digest_settings(db, organization_id)
    hours = SUMMARY_HOURS if kind == "summary" else FULL_HOURS
    now = datetime.now(timezone.utc)
    ok = _send_report(db, organization_id, settings["admin_phone"], kind=kind, since=now - timedelta(hours=hours), now=now)
    if not ok:
        raise WhatsAppError(400, "Save a Reawap API key in Settings, then try again")
    secret = _digest_secret(db, organization_id)
    key = "last_summary_at" if kind == "summary" else "last_full_at"
    secret[key] = now.isoformat()
    _write_digest_secret(db, organization_id, secret)
    return {"sent": True, "kind": kind, "to": settings["admin_phone"]}


def _send_report(db: Session, organization_id: UUID, phone: str, *, kind: str, since: datetime, now: datetime) -> bool:
    try:
        text = build_report(db, organization_id, kind=kind, since=since, now=now)
        send_whatsapp(
            db,
            organization_id,
            to=phone,
            text=text,
            idempotency_key=f"digest-{kind}-{organization_id}-{now.strftime('%Y%m%d%H')}",
        )
        return True
    except Exception:
        logger.warning("digest_send_failed kind=%s org=%s", kind, organization_id, exc_info=True)
        return False


def _actor_email(db: Session, user_id: UUID | None) -> str:
    if user_id is None:
        return ""
    user = db.get(User, user_id)
    return user.email if user is not None else ""


def _parse_ts(raw: object) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _root_secret(db: Session, organization_id: UUID) -> dict:
    row = db.scalar(select(SystemConfig).where(SystemConfig.organization_id == organization_id))
    if row is None or not row.secret_ciphertext:
        return {}
    try:
        data = decrypt_json(row.secret_nonce, row.secret_ciphertext)
    except (EncryptionError, Exception):
        return {}
    return data if isinstance(data, dict) else {}


def _digest_secret(db: Session, organization_id: UUID) -> dict:
    nested = _root_secret(db, organization_id).get("activity_digest")
    data = dict(nested) if isinstance(nested, dict) else {}
    if not data.get("admin_phone"):
        # Prefer WhatsApp settings default_to when present
        whatsapp = _root_secret(db, organization_id).get("whatsapp")
        if isinstance(whatsapp, dict):
            phone = _normalize_phone(str(whatsapp.get("default_to") or ""))
            if phone:
                data["admin_phone"] = phone
    if not data.get("admin_phone"):
        data["admin_phone"] = DEFAULT_ADMIN_PHONE
    if "enabled" not in data:
        data["enabled"] = True
    return data


def _write_digest_secret(db: Session, organization_id: UUID, digest: dict) -> None:
    row = db.scalar(select(SystemConfig).where(SystemConfig.organization_id == organization_id))
    if row is None:
        row = SystemConfig(id=uuid4(), organization_id=organization_id)
        db.add(row)
        db.flush()
    root = _root_secret(db, organization_id)
    root["activity_digest"] = digest
    nonce, ciphertext = encrypt_json(root)
    row.secret_nonce = nonce
    row.secret_ciphertext = ciphertext
    db.flush()
