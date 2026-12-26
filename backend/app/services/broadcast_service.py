"""Organization-wide in-app alerts that stay visible until admin clears them."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.domain.audit import write_audit
from app.models.entities import BroadcastAlert, Notification, User


class BroadcastError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_table(db: Session) -> None:
    bind = db.get_bind()
    BroadcastAlert.__table__.create(bind=bind, checkfirst=True)
    try:
        inspect(bind).get_columns("broadcast_alerts")
    except Exception:
        db.execute(text("SELECT 1"))


def current_alert(db: Session, user: User) -> dict:
    ensure_table(db)
    row = db.scalar(
        select(BroadcastAlert)
        .where(BroadcastAlert.organization_id == user.organization_id, BroadcastAlert.active.is_(True))
        .order_by(BroadcastAlert.created_at.desc())
    )
    if row is None:
        return {"active": False, "alert": None}
    return {"active": True, "alert": _payload(row)}


def send_alert(db: Session, actor: User, *, title: str, body: str) -> dict:
    ensure_table(db)
    heading = str(title or "").strip()[:200]
    message = str(body or "").strip()
    if not heading:
        raise BroadcastError(400, "Enter a title for the alert")
    if not message:
        raise BroadcastError(400, "Enter the alert message")
    now = datetime.now(timezone.utc)
    for row in db.scalars(
        select(BroadcastAlert).where(BroadcastAlert.organization_id == actor.organization_id, BroadcastAlert.active.is_(True))
    ).all():
        row.active = False
        row.cleared_at = now
    alert = BroadcastAlert(
        organization_id=actor.organization_id,
        title=heading,
        body=message[:4000],
        active=True,
        created_by=actor.id,
        created_at=now,
    )
    db.add(alert)
    db.flush()
    users = db.scalars(select(User).where(User.organization_id == actor.organization_id, User.is_active.is_(True))).all()
    from app.services.fcm_service import push_user_notice

    for user in users:
        db.add(
            Notification(
                user_id=user.id,
                channel="in_app",
                title=heading,
                body=message[:4000],
                status="sent",
            )
        )
        push_user_notice(db, user.id, heading, message[:1000], item_key=f"broadcast:{alert.id}")
    write_audit(
        db,
        organization_id=actor.organization_id,
        actor_user_id=actor.id,
        action="broadcast_alert_sent",
        entity_type="broadcast_alert",
        entity_id=str(alert.id),
        after={"title": heading, "recipients": len(users)},
    )
    db.flush()
    return {"active": True, "alert": _payload(alert), "recipients": len(users)}


def clear_alert(db: Session, actor: User) -> dict:
    ensure_table(db)
    now = datetime.now(timezone.utc)
    cleared = 0
    for row in db.scalars(
        select(BroadcastAlert).where(BroadcastAlert.organization_id == actor.organization_id, BroadcastAlert.active.is_(True))
    ).all():
        row.active = False
        row.cleared_at = now
        cleared += 1
    if cleared:
        write_audit(
            db,
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="broadcast_alert_cleared",
            entity_type="broadcast_alert",
            entity_id="",
            after={"cleared": cleared},
        )
    db.flush()
    return {"active": False, "alert": None, "cleared": cleared}


def _payload(row: BroadcastAlert) -> dict:
    return {
        "id": str(row.id),
        "title": row.title,
        "body": row.body,
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }
