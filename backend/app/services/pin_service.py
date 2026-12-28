"""Device PIN sign-in for the phone app."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.domain.audit import write_audit
from app.models.entities import DevicePin, User
from app.services.auth_service import AuthError, _issue_session, role_codes_for
from app.services.license_service import device_fingerprint

_PIN = re.compile(r"^\d{4,6}$")
_MAX_FAILS = 5
_LOCK_MINUTES = 15


def ensure_table(db: Session) -> None:
    DevicePin.__table__.create(bind=db.get_bind(), checkfirst=True)


def pin_is_valid(pin: str) -> bool:
    return bool(_PIN.fullmatch(str(pin or "").strip()))


def pin_status(db: Session, user: User, device_id: str) -> dict:
    ensure_table(db)
    fingerprint = device_fingerprint(device_id)
    if not fingerprint:
        return {"enabled": False}
    row = db.get(DevicePin, fingerprint)
    return {"enabled": bool(row and row.user_id == user.id)}


def set_pin(db: Session, user: User, *, pin: str, confirm_pin: str, password: str, device_id: str, ip: str) -> dict:
    ensure_table(db)
    if not verify_password(password, user.password_hash):
        raise AuthError(400, "The current password is wrong")
    if not pin_is_valid(pin):
        raise AuthError(400, "Use a PIN with 4 to 6 digits")
    if pin != confirm_pin:
        raise AuthError(400, "The PIN confirmation does not match")
    fingerprint = device_fingerprint(device_id)
    if not fingerprint:
        raise AuthError(400, "This phone could not be identified for PIN sign-in")
    row = db.get(DevicePin, fingerprint)
    if row is None:
        row = DevicePin(device_hash=fingerprint, user_id=user.id, pin_hash=hash_password(pin))
        db.add(row)
    else:
        row.user_id = user.id
        row.pin_hash = hash_password(pin)
        row.failed_count = 0
        row.locked_until = None
        row.updated_at = datetime.now(timezone.utc)
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="pin_set",
        entity_type="user",
        entity_id=str(user.id),
        ip_address=ip,
    )
    return {"enabled": True}


def clear_pin(db: Session, user: User, *, password: str, device_id: str, ip: str) -> dict:
    ensure_table(db)
    if not verify_password(password, user.password_hash):
        raise AuthError(400, "The current password is wrong")
    fingerprint = device_fingerprint(device_id)
    row = db.get(DevicePin, fingerprint) if fingerprint else None
    if row is not None and row.user_id == user.id:
        db.delete(row)
        write_audit(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="pin_cleared",
            entity_type="user",
            entity_id=str(user.id),
            ip_address=ip,
        )
    return {"enabled": False}


def verify_transaction_pin(db: Session, user: User, *, pin: str, device_id: str) -> None:
    ensure_table(db)
    fingerprint = device_fingerprint(device_id)
    if not fingerprint:
        raise AuthError(400, "This phone could not be identified for PIN confirmation")
    row = db.get(DevicePin, fingerprint)
    if row is None or row.user_id != user.id:
        raise AuthError(400, "Set a PIN on this phone first")
    now = datetime.now(timezone.utc)
    locked_until = row.locked_until
    if locked_until is not None and locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    if locked_until is not None and locked_until > now:
        raise AuthError(429, "Too many PIN attempts. Wait a few minutes and try again.")
    if not pin_is_valid(pin) or not verify_password(pin, row.pin_hash):
        row.failed_count = int(row.failed_count or 0) + 1
        if row.failed_count >= _MAX_FAILS:
            row.locked_until = now + timedelta(minutes=_LOCK_MINUTES)
            row.failed_count = 0
        raise AuthError(401, "That PIN is incorrect")
    row.failed_count = 0
    row.locked_until = None


def login_with_pin(db: Session, *, pin: str, device_id: str, ip: str, user_agent: str) -> tuple[User, str, str, list[str]]:
    ensure_table(db)
    fingerprint = device_fingerprint(device_id)
    if not fingerprint:
        raise AuthError(400, "This phone could not be identified for PIN sign-in")
    row = db.get(DevicePin, fingerprint)
    if row is None:
        raise AuthError(401, "PIN sign-in is not set on this phone. Use email and password.")
    now = datetime.now(timezone.utc)
    locked_until = row.locked_until
    if locked_until is not None and locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    if locked_until is not None and locked_until > now:
        raise AuthError(429, "Too many PIN attempts. Wait a few minutes or use email and password.")
    if not pin_is_valid(pin) or not verify_password(pin, row.pin_hash):
        row.failed_count = int(row.failed_count or 0) + 1
        if row.failed_count >= _MAX_FAILS:
            row.locked_until = now + timedelta(minutes=_LOCK_MINUTES)
            row.failed_count = 0
        raise AuthError(401, "That PIN is incorrect")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        db.delete(row)
        raise AuthError(401, "PIN sign-in is not set on this phone. Use email and password.")
    row.failed_count = 0
    row.locked_until = None
    roles = role_codes_for(db, user.id)
    from app.services.setup_service import totp_enabled

    if totp_enabled(db, user.id):
        write_audit(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="login_mfa_required",
            entity_type="user",
            entity_id=str(user.id),
            ip_address=ip,
        )
        return user, "", "", roles
    access, refresh = _issue_session(db, user, roles, ip, user_agent)
    write_audit(db, organization_id=user.organization_id, actor_user_id=user.id, action="pin_login", entity_type="user", entity_id=str(user.id), ip_address=ip)
    return user, access, refresh, roles
