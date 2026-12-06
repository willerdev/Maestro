"""In-app support tickets with WhatsApp notify for users and admins."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.audit import write_audit
from app.models.entities import SupportTicket, User
from app.services.activity_digest_service import DEFAULT_ADMIN_PHONE, digest_settings
from app.services.whatsapp_notice_service import notify_account, notify_user
from app.services.whatsapp_service import send_whatsapp


class SupportError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_support_table(db: Session) -> None:
    SupportTicket.__table__.create(bind=db.get_bind(), checkfirst=True)


def list_mine(db: Session, user: User) -> list[dict]:
    ensure_support_table(db)
    rows = db.scalars(
        select(SupportTicket)
        .where(SupportTicket.user_id == user.id)
        .order_by(SupportTicket.created_at.desc())
        .limit(50)
    ).all()
    return [_public(row) for row in rows]


def list_org(db: Session, organization_id: UUID) -> list[dict]:
    ensure_support_table(db)
    rows = db.scalars(
        select(SupportTicket)
        .where(SupportTicket.organization_id == organization_id)
        .order_by(SupportTicket.created_at.desc())
        .limit(100)
    ).all()
    return [_public(row, include_user=True, db=db) for row in rows]


def create_ticket(db: Session, user: User, subject: str, body: str, ip: str = "") -> dict:
    ensure_support_table(db)
    subject = subject.strip()[:160]
    body = body.strip()[:4000]
    if len(subject) < 3:
        raise SupportError(400, "Enter a short subject")
    if len(body) < 5:
        raise SupportError(400, "Describe the issue")
    row = SupportTicket(
        id=uuid4(),
        organization_id=user.organization_id,
        user_id=user.id,
        subject=subject,
        body=body,
        status="open",
    )
    db.add(row)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="support_ticket_created",
        entity_type="support_ticket",
        entity_id=str(row.id),
        after={"subject": subject},
        ip_address=ip,
    )
    notify_account(
        db,
        user.id,
        f"Support: we received your ticket “{subject}”. We will reply here and in Support.",
        category="support",
    )
    _notify_admin(db, user.organization_id, f"New support ticket from {user.email}: {subject}\n{body[:500]}")
    return _public(row)


def reply_ticket(db: Session, actor: User, ticket_id: UUID, reply: str, ip: str = "") -> dict:
    ensure_support_table(db)
    row = db.get(SupportTicket, ticket_id)
    if row is None or row.organization_id != actor.organization_id:
        raise SupportError(404, "Ticket not found")
    text = reply.strip()[:4000]
    if len(text) < 2:
        raise SupportError(400, "Enter a reply")
    row.admin_reply = text
    row.status = "replied"
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    write_audit(
        db,
        organization_id=actor.organization_id,
        actor_user_id=actor.id,
        action="support_ticket_replied",
        entity_type="support_ticket",
        entity_id=str(row.id),
        ip_address=ip,
    )
    notify_user(
        db,
        row.user_id,
        f"Support reply on “{row.subject}”: {text[:1500]}",
        category="support",
    )
    return _public(row, include_user=True, db=db)


def close_ticket(db: Session, actor: User, ticket_id: UUID, ip: str = "", *, admin: bool = False) -> dict:
    ensure_support_table(db)
    row = db.get(SupportTicket, ticket_id)
    if row is None or row.organization_id != actor.organization_id:
        raise SupportError(404, "Ticket not found")
    if not admin and row.user_id != actor.id:
        raise SupportError(403, "You can only close your own tickets")
    row.status = "closed"
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return _public(row, include_user=True, db=db)


def _notify_admin(db: Session, organization_id: UUID, text: str) -> None:
    try:
        phone = digest_settings(db, organization_id).get("admin_phone") or DEFAULT_ADMIN_PHONE
        send_whatsapp(db, organization_id, to=phone, text=text[:4096])
    except Exception:
        return


def _public(row: SupportTicket, *, include_user: bool = False, db: Session | None = None) -> dict:
    body = {
        "id": str(row.id),
        "subject": row.subject,
        "body": row.body,
        "status": row.status,
        "admin_reply": row.admin_reply,
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
    }
    if include_user and db is not None:
        user = db.get(User, row.user_id)
        body["user_email"] = user.email if user is not None else ""
        body["user_id"] = str(row.user_id)
    return body
