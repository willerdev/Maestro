"""Owner tools for one-person phone notices and installed app versions."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import DeviceAppVersion, DevicePushToken, User
from app.services.app_update_service import AppUpdateError, load_manifest

OWNER_EMAIL = "willeratmit12@gmail.com"


class AdminPushError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_table(db: Session) -> None:
    DeviceAppVersion.__table__.create(bind=db.get_bind(), checkfirst=True)


def require_owner(user: User) -> None:
    if str(user.email or "").strip().lower() != OWNER_EMAIL:
        raise AdminPushError(403, "Only the Maestro owner can open this screen")


def save_app_version(db: Session, user: User, version: str, version_code: int, platform: str = "android") -> dict:
    ensure_table(db)
    name = str(version or "").strip()[:32]
    try:
        code = int(version_code or 0)
    except (TypeError, ValueError) as exc:
        raise AdminPushError(400, "Enter the installed app version") from exc
    if not name or code <= 0:
        raise AdminPushError(400, "Enter the installed app version")
    kind = (platform or "android").strip().lower()[:16] or "android"
    row = db.get(DeviceAppVersion, user.id)
    now = datetime.now(timezone.utc)
    if row is None:
        row = DeviceAppVersion(user_id=user.id, version=name, version_code=code, platform=kind, updated_at=now)
        db.add(row)
    else:
        row.version = name
        row.version_code = code
        row.platform = kind
        row.updated_at = now
    db.flush()
    return {"saved": True, "version": row.version, "version_code": row.version_code}


def list_app_users(db: Session, actor: User) -> dict:
    require_owner(actor)
    ensure_table(db)
    latest_version, latest_code = _published()
    users = db.scalars(select(User).order_by(User.email.asc())).all()
    versions = {row.user_id: row for row in db.scalars(select(DeviceAppVersion)).all()}
    token_users = set(db.scalars(select(DevicePushToken.user_id).distinct()).all())
    rows = []
    latest_count = 0
    older_count = 0
    unknown_count = 0
    for user in users:
        reported = versions.get(user.id)
        code = int(reported.version_code) if reported is not None else 0
        if reported is None or code <= 0:
            status = "unknown"
            unknown_count += 1
        elif latest_code and code >= latest_code:
            status = "latest"
            latest_count += 1
        else:
            status = "older"
            older_count += 1
        rows.append(
            {
                "id": str(user.id),
                "email": user.email,
                "name": user.full_name or "",
                "active": bool(user.is_active),
                "version": reported.version if reported is not None else "",
                "version_code": code,
                "status": status,
                "push_ready": user.id in token_users,
                "reported_at": reported.updated_at.isoformat() if reported is not None and reported.updated_at else "",
            }
        )
    return {
        "latest_version": latest_version,
        "latest_version_code": latest_code,
        "latest_count": latest_count,
        "older_count": older_count,
        "unknown_count": unknown_count,
        "users": rows,
    }


def send_person_push(db: Session, actor: User, *, user_id: str = "", email: str = "", title: str = "", body: str = "") -> dict:
    require_owner(actor)
    heading = str(title or "").strip()[:200]
    text = str(body or "").strip()[:1000]
    if not heading or not text:
        raise AdminPushError(400, "Enter a title and a message")
    target = _target(db, user_id, email)
    from app.services.fcm_service import push_ready, push_user_notice

    if not push_ready():
        raise AdminPushError(400, "Phone push is not configured yet. Add FIREBASE_SERVICE_ACCOUNT_JSON on the server.")
    sent = push_user_notice(db, target.id, heading, text, repeat=True)
    if not sent:
        raise AdminPushError(400, "That phone has not allowed notifications, or the notice could not be sent.")
    return {"sent": True, "email": target.email}


def _target(db: Session, user_id: str, email: str) -> User:
    target = None
    cleaned_id = str(user_id or "").strip()
    cleaned_email = str(email or "").strip().lower()
    if cleaned_id:
        try:
            from uuid import UUID

            target = db.get(User, UUID(cleaned_id))
        except ValueError as exc:
            raise AdminPushError(400, "Choose a person") from exc
    elif cleaned_email:
        target = db.scalar(select(User).where(User.email == cleaned_email))
    if target is None:
        raise AdminPushError(404, "That person was not found")
    return target


def _published() -> tuple[str, int]:
    try:
        manifest = load_manifest()
    except AppUpdateError:
        return "", 0
    version = str(manifest.get("version") or "").strip()
    try:
        code = int(manifest.get("version_code") or 0)
    except (TypeError, ValueError):
        code = 0
    return version, code
